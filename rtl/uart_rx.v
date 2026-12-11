`include "uart_params.vh"
// 接收采样：找下降起位后中位采样；数据位按 msb_first 给定的次序还原。
//   msb_first=0：低位先出（首个采样位落 bit0，标准 UART）
//   msb_first=1：高位先出（首个采样位落 bit7，还原值为原字节按位翻转）
// 起止位、校验位的格数完全不变；奇偶由异或得出，对位序置换不敏感。
module uart_rx (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tick,
    input  wire       line_in,
    input  wire       use_parity,
    input  wire       expect_odd,
    input  wire       msb_first,   // 顺序裁决源（位移旁路钩寄存后的有效次序）
    output reg        busy,
    output reg [7:0]  data,
    output reg        frame_err,
    output reg        parity_err,
    output reg        done,
    // 逐位采样旁路口：供双线钩各槽私有移位解码与逐拍对账
    output wire       bit_valid,
    output wire       bit_level
);
    reg [3:0] state;
    reg [7:0] shift;
    reg [3:0] bit_idx;
    reg       saw_start;
    reg       sample_par;

    localparam S_IDLE  = 4'd0;
    localparam S_START = 4'd1;
    localparam S_DATA  = 4'd2;
    localparam S_PAR   = 4'd3;
    localparam S_STOP  = 4'd4;

    wire calc_par = expect_odd ? ~(^shift) : ^(shift);

    assign bit_valid = (state == S_DATA) && tick;
    assign bit_level = line_in;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state      <= S_IDLE;
            busy       <= 1'b0;
            data       <= 8'h00;
            frame_err  <= 1'b0;
            parity_err <= 1'b0;
            done       <= 1'b0;
            shift      <= 8'h00;
            bit_idx    <= 4'd0;
            saw_start  <= 1'b0;
            sample_par <= 1'b0;
        end else begin
            done <= 1'b0;
            case (state)
                S_IDLE: begin
                    busy <= 1'b0;
                    if (!line_in) begin
                        busy      <= 1'b1;
                        saw_start <= 1'b1;
                        bit_idx   <= 4'd0;
                        shift     <= 8'h00;
                        state     <= S_START;
                    end
                end
                S_START: if (tick) begin
                    // 中位应仍为低
                    if (line_in) begin
                        frame_err <= 1'b1;
                        busy      <= 1'b0;
                        state     <= S_IDLE;
                    end else state <= S_DATA;
                end
                S_DATA: if (tick) begin
                    // 顺序裁决：低位先出则右移、首入高位；高位先出则左移、首入低位。
                    if (msb_first) shift <= {shift[6:0], line_in};
                    else           shift <= {line_in, shift[7:1]};
                    if (bit_idx == 4'd7) begin
                        bit_idx <= 4'd0;
                        state   <= use_parity ? S_PAR : S_STOP;
                    end else bit_idx <= bit_idx + 1'b1;
                end
                S_PAR: if (tick) begin
                    sample_par <= line_in;
                    state      <= S_STOP;
                end
                S_STOP: if (tick) begin
                    frame_err  <= (line_in != 1'b1);
                    parity_err <= use_parity ? (sample_par != calc_par) : 1'b0;
                    data       <= shift;
                    done       <= 1'b1;
                    busy       <= 1'b0;
                    state      <= S_IDLE;
                end
                default: state <= S_IDLE;
            endcase
        end
    end
endmodule
