// 邻线双线钩（已接入、非直通）：并排邻签槽位上的两路独立移位解码。
//
// 甲槽(a)与乙槽(b)各有一套私有移位寄存器、锁存字节与锁定标志：
//   - 共用时钟/复位，但数据通路完全分开，没有任何共享可变状态；
//   - 每槽按自身 lane_msb 次序逐位移入（来自位移旁路钩的同一份次序源，
//     但两槽各自寄存，互不覆盖）；
//   - bit_valid 是接收侧逐位采样旁路，甲槽吃本路采样、乙槽吃邻路采样，
//     本路事件绝不改写乙槽私有结果；
//   - 收字锁存的是本槽私有移位解码结果（不是透传输入），因此两槽读数
//     天然按同一份有效次序解出，字节不同时双线程并行读取拿到两份独立账目。
module dual_lane (
    input  wire       clk,
    input  wire       rst_n,
    // 甲槽私有通路
    input  wire [7:0] a_in,
    input  wire       a_valid,
    input  wire       a_bit_valid,
    input  wire       a_bit_level,
    input  wire       a_msb,
    output reg  [7:0] a_out,
    output reg        a_lock,
    output reg  [7:0] a_shifted,
    // 乙槽私有通路（与甲槽无任何共享寄存器）
    input  wire [7:0] b_in,
    input  wire       b_valid,
    input  wire       b_bit_valid,
    input  wire       b_bit_level,
    input  wire       b_msb,
    output reg  [7:0] b_out,
    output reg        b_lock,
    output reg  [7:0] b_shifted
);
    // 有效拍当拍的最后一位可能仍在 a_shifted 的下一拍，故在 valid 拍用
    // “当前移位 + 已移入位”求本槽终值，避免读到少一位的影子寄存器。
    wire [7:0] a_shifted_eff = a_bit_valid
        ? (a_msb ? {a_shifted[6:0], a_bit_level} : {a_bit_level, a_shifted[7:1]})
        : a_shifted;
    wire [7:0] b_shifted_eff = b_bit_valid
        ? (b_msb ? {b_shifted[6:0], b_bit_level} : {b_bit_level, b_shifted[7:1]})
        : b_shifted;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            // 甲槽私有寄存器
            a_out     <= 8'h00;
            a_lock    <= 1'b0;
            a_shifted <= 8'h00;
        end else begin
            if (a_bit_valid) begin
                if (a_msb) a_shifted <= {a_shifted[6:0], a_bit_level};
                else       a_shifted <= {a_bit_level, a_shifted[7:1]};
            end
            if (a_valid) begin
                a_out  <= a_shifted_eff;
                a_lock <= 1'b1;
            end
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            // 乙槽私有寄存器：与甲槽 always 块物理分离
            b_out     <= 8'h00;
            b_lock    <= 1'b0;
            b_shifted <= 8'h00;
        end else begin
            if (b_bit_valid) begin
                if (b_msb) b_shifted <= {b_shifted[6:0], b_bit_level};
                else       b_shifted <= {b_bit_level, b_shifted[7:1]};
            end
            if (b_valid) begin
                b_out  <= b_shifted_eff;
                b_lock <= 1'b1;
            end
        end
    end
endmodule
