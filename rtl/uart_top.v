`include "uart_params.vh"
// 合装顶层：节拍 + 发送 + 接收 + 奇偶 + 断流 + 位移旁路钩 + 双线旁路钩 + 合装钩
module uart_top (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tx_start,
    input  wire [7:0] tx_data,
    input  wire       use_parity,
    input  wire       odd_mode,
    input  wire       loopback,
    input  wire       ext_line_in,
    // 移位次序口径：shift_policy_msb=0 低位先出(shift_lsb)，=1 高位先出(shift_msb)
    input  wire       shift_policy_msb,
    output wire       line_out,
    output wire       tx_busy,
    output wire       tx_done,
    output wire [7:0] rx_data,
    output wire       rx_busy,
    output wire       rx_done,
    output wire       frame_err,
    output wire       parity_err,
    output wire       break_seen,
    output wire       sticky,
    // 位移旁路钩与双线旁路钩的对外观测口（供三页对拍）
    output wire       shift_msb_eff,
    output wire [7:0] shift_shadow,
    output wire [7:0] lane_a_shifted,
    output wire [7:0] lane_b_shifted,
    output wire       lane_a_lock,
    output wire       lane_b_lock
);
    wire tick;
    wire parity_bit;
    wire line_rx;
    wire msb_eff;
    wire [7:0] shadow;
    wire rx_bit_valid, rx_bit_level;
    wire [7:0] lane_a, lane_b;

    baud_gen u_baud (
        .clk(clk), .rst_n(rst_n), .enable(1'b1), .tick(tick)
    );

    parity_unit u_par (
        .data(tx_data), .odd_mode(odd_mode), .parity_bit(parity_bit)
    );

    uart_tx u_tx (
        .clk(clk), .rst_n(rst_n), .tick(tick), .start(tx_start),
        .data(tx_data), .parity_bit(parity_bit), .use_parity(use_parity),
        .busy(tx_busy), .line_out(line_out), .done(tx_done)
    );

    assign line_rx = loopback ? line_out : ext_line_in;

    // 位移旁路钩：把口径寄存成“有效次序”，接收与双线两路都从这里取同一档。
    shift_pick u_shift (
        .clk(clk), .rst_n(rst_n), .policy_msb(shift_policy_msb),
        .shift_en(rx_bit_valid), .bit_in(rx_bit_level),
        .msb_first(msb_eff), .bit_order_tag(),
        .shifted(shadow), .shift_seen(), .pulse_out()
    );

    uart_rx u_rx (
        .clk(clk), .rst_n(rst_n), .tick(tick), .line_in(line_rx),
        .use_parity(use_parity), .expect_odd(odd_mode), .msb_first(msb_eff),
        .busy(rx_busy), .data(rx_data), .frame_err(frame_err),
        .parity_err(parity_err), .done(rx_done),
        .bit_valid(rx_bit_valid), .bit_level(rx_bit_level)
    );

    wire [7:0] hold_count;
    wire [3:0] accepted_id;
    wire       batch_reject;

    break_watch u_brk (
        .clk(clk), .rst_n(rst_n), .line_in(line_rx), .break_seen(break_seen),
        .hold_count(hold_count)
    );

    sticky_err u_sticky (
        .clk(clk), .rst_n(rst_n),
        .err_pulse(frame_err | parity_err), .clear(1'b0), .sticky(sticky)
    );

    // 双线旁路钩：甲槽挂本路发送字节，乙槽挂本路接收字节；两槽各自移位解码。
    dual_lane u_dual (
        .clk(clk), .rst_n(rst_n),
        .a_in(tx_data), .a_valid(tx_done), .a_bit_valid(rx_bit_valid),
        .a_bit_level(rx_bit_level), .a_msb(msb_eff),
        .a_out(lane_a), .a_lock(lane_a_lock), .a_shifted(lane_a_shifted),
        .b_in(rx_data), .b_valid(rx_done), .b_bit_valid(rx_bit_valid),
        .b_bit_level(rx_bit_level), .b_msb(msb_eff),
        .b_out(lane_b), .b_lock(lane_b_lock), .b_shifted(lane_b_shifted)
    );

    batch_lane u_batch (
        .clk(clk), .rst_n(rst_n), .pack_id(4'd1), .pack_bad(1'b0),
        .accepted_id(accepted_id), .reject(batch_reject)
    );

    assign shift_msb_eff = msb_eff;
    assign shift_shadow  = shadow;
endmodule
