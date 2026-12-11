`timescale 1ns/1ps
`include "uart_params.vh"
// 移位次序批次台（四组字节样本：分叉 1/2/3 + 对称对照 4）
//
// 一次仿真只跑一种次序，由 plusarg 选择：
//   +SHIFT_MSB=0 -> shift_lsb 低位先出（首个数据位落 bit0）
//   +SHIFT_MSB=1 -> shift_msb 高位先出（首个数据位落 bit7，收字为原字节按位翻转）
//
// 数据位宽与起止位数不变；发沿线拍逐格记录线上电平与该拍有效次序，
// 收字来自真实 uart_rx 的 done/data，本台再用同一份沿拍按当前次序回解一次，
// 三者（发送值 / 沿拍回解 / 收字成列）必须一致，才能证明两页没有脱节。
module tb_shift;
    reg clk = 0;
    always #1 clk = ~clk;

    reg rst_n;
    reg start;
    reg [7:0] din;
    wire line, tx_busy, tx_done, rx_busy, rx_done, ferr, perr, brk, sticky;
    wire [7:0] dout;
    wire msb_eff;
    wire [7:0] shadow;
    wire [7:0] la_sh, lb_sh;
    wire la_lk, lb_lk;

    reg [31:0] msb_arg;
    reg        msb;

    uart_top dut (
        .clk(clk), .rst_n(rst_n), .tx_start(start), .tx_data(din),
        .use_parity(1'b1), .odd_mode(1'b0), .loopback(1'b1), .ext_line_in(1'b1),
        .shift_policy_msb(msb),
        .line_out(line), .tx_busy(tx_busy), .tx_done(tx_done),
        .rx_data(dout), .rx_busy(rx_busy), .rx_done(rx_done),
        .frame_err(ferr), .parity_err(perr), .break_seen(brk), .sticky(sticky),
        .shift_msb_eff(msb_eff), .shift_shadow(shadow),
        .lane_a_shifted(la_sh), .lane_b_shifted(lb_sh),
        .lane_a_lock(la_lk), .lane_b_lock(lb_lk)
    );

    localparam S_IDLE = 0, S_START = 1, S_DATA = 2, S_PAR = 3, S_STOP = 4;

    // 发沿线拍 / 收字成列账目
    integer beat_no;
    integer rx_count;
    reg [7:0] rx_list [0:15];
    reg [7:0] beat_bits;      // 本帧已采到的 8 个数据位（d0 对应 bit0）
    integer bit_count;
    integer d_count;
    integer order_mismatch;
    integer frame_order_seen;
    integer fail_count;
    reg [127:0] cur_id;

    wire [3:0] rx_state = dut.u_rx.state;
    wire [3:0] rx_bit_idx = dut.u_rx.bit_idx;

    // 逐格沿拍：与 uart_rx 同拍同电平（NBA 更新前的值正是采样值）
    always @(posedge clk) begin
        if (rst_n && (rx_state != S_IDLE)) begin
            if (dut.tick) begin
                case (rx_state)
                    S_START: begin
                        $display("SFACCT BEAT id=%0s beat=%0d cell=start level=%0d order=%0d",
                                 cur_id, beat_no, dut.line_rx, msb_eff);
                        beat_no <= beat_no + 1;
                        bit_count <= 0;
                        beat_bits <= 8'h00;
                        frame_order_seen <= msb_eff;
                    end
                    S_DATA: begin
                        $display("SFACCT BEAT id=%0s beat=%0d cell=d%0d level=%0d order=%0d",
                                 cur_id, beat_no, rx_bit_idx, dut.line_rx, msb_eff);
                        beat_bits[rx_bit_idx] <= dut.line_rx;
                        beat_no <= beat_no + 1;
                        bit_count <= bit_count + 1;
                        if (msb_eff !== frame_order_seen) order_mismatch <= order_mismatch + 1;
                    end
                    S_PAR: begin
                        $display("SFACCT BEAT id=%0s beat=%0d cell=parity level=%0d order=%0d",
                                 cur_id, beat_no, dut.line_rx, msb_eff);
                        beat_no <= beat_no + 1;
                    end
                    S_STOP: begin
                        $display("SFACCT BEAT id=%0s beat=%0d cell=stop level=%0d order=%0d",
                                 cur_id, beat_no, dut.line_rx, msb_eff);
                        beat_no <= beat_no + 1;
                    end
                    default: ;
                endcase
            end
        end
    end

    always @(posedge clk) begin
        if (rst_n && rx_done) begin
            rx_list[rx_count] <= dout;
            $display("SFACCT RX id=%0s seq=%0d byte=%02h order=%0d fe=%0d pe=%0d",
                     cur_id, rx_count, dout, msb_eff, ferr, perr);
            rx_count <= rx_count + 1;
        end
    end

    function [7:0] bitrev;
        input [7:0] v;
        integer i;
        begin
            for (i = 0; i < 8; i = i + 1) bitrev[i] = v[7 - i];
        end
    endfunction

    task send_byte;
        input [7:0] b;
        begin
            @(negedge clk);
            din = b; start = 1;
            @(negedge clk); start = 0;
            wait (rx_done);
            @(posedge clk);   // 等一拍让 rx_done 采集块在本组 id 下落账
            @(negedge clk);
        end
    endtask

    // 单组样本：发送 -> 收字 -> 沿拍回解 -> 两页互证
    task run_group;
        input [127:0] sid;
        input [7:0]   sent;
        reg [7:0] exp_rx;
        reg [7:0] back;
        integer i;
        begin
            cur_id = sid;
            beat_no = 0;
            bit_count = 0;
            frame_order_seen = msb;
            exp_rx = msb ? bitrev(sent) : sent;
            $display("SFACCT SCEN id=%0s sent=%02h expect=%02h order=%0d policy_msb=%0d",
                     sid, sent, exp_rx, msb, msb);
            send_byte(sent);

            // 沿拍回解：d0..d7 线上电平按当前次序还原
            back = 8'h00;
            for (i = 0; i < 8; i = i + 1) begin
                if (msb) back[7 - i] = beat_bits[i];
                else     back[i]     = beat_bits[i];
            end

            if (dout !== exp_rx) begin
                $display("SFACCT SCEN_DONE id=%0s result=FAIL kind=rx want=%02h got=%02h",
                         sid, exp_rx, dout);
                fail_count = fail_count + 1;
            end else if (back !== exp_rx) begin
                $display("SFACCT SCEN_DONE id=%0s result=FAIL kind=edges want=%02h got=%02h",
                         sid, exp_rx, back);
                fail_count = fail_count + 1;
            end else if (bit_count !== 8) begin
                $display("SFACCT SCEN_DONE id=%0s result=FAIL kind=bits want=8 got=%0d",
                         sid, bit_count);
                fail_count = fail_count + 1;
            end else if (frame_order_seen !== msb) begin
                $display("SFACCT SCEN_DONE id=%0s result=FAIL kind=order", sid);
                fail_count = fail_count + 1;
            end else begin
                $display("SFACCT SCEN_DONE id=%0s result=PASS rx=%02h edges=%02h order=%0d",
                         sid, dout, back, msb);
            end

            // 分叉/对称的跨次序对调由 Python 账目裁决（同一份样本跑两档再比），
            // 本台只保证单次运行内发送值、沿拍回解、收字三者同次序一致。
        end
    endtask

    initial begin
        msb = 1'b0;
        if ($value$plusargs("SHIFT_MSB=%d", msb_arg)) msb = msb_arg[0];
        fail_count = 0;
        order_mismatch = 0;
        beat_bits = 8'h00;
        bit_count = 0;
        rx_count = 0;
        rst_n = 1'b0; start = 0; din = 0;
        cur_id = "boot";
        repeat (4) @(negedge clk);
        rst_n = 1'b1;
        repeat (2) @(negedge clk);
        $display("SFACCT RUN policy_msb=%0d order=%0s (0=shift_lsb 1=shift_msb)",
                 msb, msb ? "msb" : "lsb");
        $display("SFACCT COLD order=%0d rx_order=%0d", msb, msb_eff);

        // 四组字节：1/2 为互为按位翻转的分叉对，3 为另一排列的分叉样本，4 为对称对照。
        run_group("fork_a",       8'h96);
        run_group("fork_b",       8'h69);
        run_group("fork_c",       8'hB4);
        run_group("sym",          8'h3C);

        if (order_mismatch != 0) begin
            $display("SFACCT ORDER_TEAR count=%0d", order_mismatch);
            fail_count = fail_count + 1;
        end
        $display("SFACCT_ALL_PASS policy_msb=%0d failures=%0d", msb, fail_count);
        if (fail_count == 0) begin
            $display("SHIFT_WAVE_PASS order=%0s policy_msb=%0d", msb ? "msb" : "lsb", msb);
            $display("TB_PASS shift policy_msb=%0d", msb);
        end else begin
            $display("SHIFT_FAIL failures=%0d", fail_count);
        end
        $finish;
    end

    initial begin
        #1_000_000;
        $display("SHIFT_TIMEOUT");
        $finish;
    end
endmodule
