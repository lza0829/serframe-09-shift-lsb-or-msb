`timescale 1ns/1ps
// 邻线禁串：位移旁路钩 + 双线旁路钩真实接入（非直通空桩）
//
// 甲槽与乙槽各有一份私有串行帧（起位/d0..d7/校验/止位，数据位宽与格数不变）。
// 两条线各自按当前次序逐位移入本槽私有的移位寄存器，收字由本槽锁存给出。
// 断言：
//   1) 两槽收字与移位影子各自等于按当前次序对私有沿拍解码的结果；
//   2) 甲槽激励不会改写乙槽私有结果，反之亦然（交错驱动 + 中途夹一记甲槽事件）；
//   3) 两槽字节集合必须不同，双线程并行读取不可能拿到同一份。
module tb_neighbor_dual;
    reg clk = 0;
    always #1 clk = ~clk;

    reg rst_n;
    reg [31:0] msb_arg;
    reg        msb;

    reg        a_start, b_start;
    reg [7:0]  a_din, b_din;
    wire       a_line, b_line;
    wire       a_tx_done, a_rx_done, b_tx_done, b_rx_done;
    wire [7:0] a_rx, b_rx;
    wire       a_bit_v, a_bit_l, b_bit_v, b_bit_l;
    wire       a_busy, b_busy, a_fe, a_pe, b_fe, b_pe;
    wire       tick;

    baud_gen u_baud (.clk(clk), .rst_n(rst_n), .enable(1'b1), .tick(tick));

    // 甲槽本路成帧（发送侧仍按标准格序移出，接收侧按当前次序还原）
    uart_tx u_tx_a (
        .clk(clk), .rst_n(rst_n), .tick(tick), .start(a_start),
        .data(a_din), .parity_bit(^a_din), .use_parity(1'b1),
        .busy(a_busy), .line_out(a_line), .done(a_tx_done)
    );

    uart_rx u_rx_a (
        .clk(clk), .rst_n(rst_n), .tick(tick), .line_in(a_line),
        .use_parity(1'b1), .expect_odd(1'b0), .msb_first(msb),
        .busy(), .data(a_rx), .frame_err(a_fe), .parity_err(a_pe), .done(a_rx_done),
        .bit_valid(a_bit_v), .bit_level(a_bit_l)
    );

    uart_tx u_tx_b (
        .clk(clk), .rst_n(rst_n), .tick(tick), .start(b_start),
        .data(b_din), .parity_bit(^b_din), .use_parity(1'b1),
        .busy(b_busy), .line_out(b_line), .done(b_tx_done)
    );
    uart_rx u_rx_b (
        .clk(clk), .rst_n(rst_n), .tick(tick), .line_in(b_line),
        .use_parity(1'b1), .expect_odd(1'b0), .msb_first(msb),
        .busy(), .data(b_rx), .frame_err(b_fe), .parity_err(b_pe), .done(b_rx_done),
        .bit_valid(b_bit_v), .bit_level(b_bit_l)
    );

    wire [7:0] ao, bo, a_sh, b_sh;
    wire       a_lk, b_lk;
    dual_lane u_dual (
        .clk(clk), .rst_n(rst_n),
        .a_in(a_din), .a_valid(a_tx_done), .a_bit_valid(a_bit_v),
        .a_bit_level(a_bit_l), .a_msb(msb),
        .a_out(ao), .a_lock(a_lk), .a_shifted(a_sh),
        .b_in(b_din), .b_valid(b_tx_done), .b_bit_valid(b_bit_v),
        .b_bit_level(b_bit_l), .b_msb(msb),
        .b_out(bo), .b_lock(b_lk), .b_shifted(b_sh)
    );

    integer fail_count;
    integer a_cnt, b_cnt;
    always @(posedge clk) begin
        if (!rst_n) begin a_cnt <= 0; b_cnt <= 0; end
        else begin
            if (a_rx_done) a_cnt <= a_cnt + 1;
            if (b_rx_done) b_cnt <= b_cnt + 1;
        end
    end

    function [7:0] bitrev;
        input [7:0] v;
        integer i;
        begin
            for (i = 0; i < 8; i = i + 1) bitrev[i] = v[7 - i];
        end
    endfunction

    task send_a;
        input [7:0] b;
        begin
            @(negedge clk); a_din = b; a_start = 1;
            @(negedge clk); a_start = 0;
        end
    endtask

    task send_b;
        input [7:0] b;
        begin
            @(negedge clk); b_din = b; b_start = 1;
            @(negedge clk); b_start = 0;
        end
    endtask

    // 期望：低位先出收原值，高位先出收按位翻转
    function [7:0] expect_of;
        input [7:0] v;
        begin
            expect_of = msb ? bitrev(v) : v;
        end
    endfunction

    initial begin
        msb = 1'b0;
        if ($value$plusargs("SHIFT_MSB=%d", msb_arg)) msb = msb_arg[0];
        fail_count = 0;
        rst_n = 0; a_start = 0; b_start = 0; a_din = 0; b_din = 0;
        repeat (4) @(negedge clk);
        rst_n = 1;
        repeat (2) @(negedge clk);
        $display("DUAL_RUN policy_msb=%0d order=%0s", msb, msb ? "msb" : "lsb");

        // 交错驱动：乙槽先起，甲槽紧跟着起，两帧在时间上重叠，验证互不改写。
        send_b(8'hAA);
        send_a(8'h11);
        wait (a_cnt == 1 && b_cnt == 1);
        repeat (3) @(negedge clk);

        // 甲槽事件不得改写乙槽：再发一帧甲槽（不同字节），乙槽保持上一次私有值。
        send_a(8'h22);
        wait (a_cnt == 2);
        repeat (3) @(negedge clk);

        // 乙槽事件同样不得改写甲槽。
        send_b(8'hCC);
        wait (b_cnt == 2);
        repeat (3) @(negedge clk);

        if (ao !== expect_of(8'h22) || !a_lk) begin
            $display("DUAL_FAIL a_out=%02h want=%02h lock=%0d", ao, expect_of(8'h22), a_lk);
            fail_count = fail_count + 1;
        end
        if (bo !== expect_of(8'hCC) || !b_lk) begin
            $display("DUAL_FAIL b_out=%02h want=%02h lock=%0d", bo, expect_of(8'hCC), b_lk);
            fail_count = fail_count + 1;
        end
        if (a_sh !== expect_of(8'h22)) begin
            $display("DUAL_FAIL a_shifted=%02h want=%02h", a_sh, expect_of(8'h22));
            fail_count = fail_count + 1;
        end
        if (b_sh !== expect_of(8'hCC)) begin
            $display("DUAL_FAIL b_shifted=%02h want=%02h", b_sh, expect_of(8'hCC));
            fail_count = fail_count + 1;
        end
        if (ao == bo) begin
            $display("DUAL_FAIL lanes share one value %02h", ao);
            fail_count = fail_count + 1;
        end
        if (a_rx !== expect_of(8'h22) || b_rx !== expect_of(8'hCC)) begin
            $display("DUAL_FAIL rx mismatch a_rx=%02h b_rx=%02h", a_rx, b_rx);
            fail_count = fail_count + 1;
        end

        if (fail_count == 0) begin
            $display("DUAL_ISOLATION_OK a=%02h b=%02h policy_msb=%0d", ao, bo, msb);
            $display("TB_PASS neighbor policy_msb=%0d", msb);
        end else begin
            $display("DUAL_FAILED failures=%0d", fail_count);
        end
        $finish;
    end

    initial begin
        #1_000_000;
        $display("DUAL_TIMEOUT");
        $finish;
    end
endmodule
