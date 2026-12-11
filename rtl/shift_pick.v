// 位移旁路钩（已接入、非直通）：串行移位次序的可切换裁决点。
//
// 线上比特仍由发送侧按起位/数据/校验/止位的既有格数逐拍移出；
// 本钩只裁决“接收侧按哪一档还原数据位”：
//   policy_msb = 0（shift_lsb 低位先出）：
//       采样比特从移位寄存器高位挤入、整体右移，先到的 b0 最终落在 bit1 之前的
//       低权重次序，还原值 == 发送字节本身。
//   policy_msb = 1（shift_msb 高位先出）：
//       采样比特低位进入、整体左移，先到的 b0 最终落在最高权重，
//       还原值 == 发送字节的按位翻转，与低位先出档在可分叉样本上必然不同。
//
// 钩内保存寄存后的有效次序 msb_first 与一份并行的移位影子寄存器 shifted，
// 供发沿线拍说明与收字成列逐拍互证；msb_first 是接收与双线两路的共同次序源，
// 不再是把输入一路透传的空桩。
module shift_pick #(
    parameter integer DEFAULT_MSB = 0
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       policy_msb,   // 0=低位先出 1=高位先出（口径选择）
    input  wire       shift_en,     // 每个数据位采样拍有效
    input  wire       bit_in,       // 该拍线上电平
    output wire       msb_first,    // 寄存后的有效移位次序（接收/双线共用）
    output wire       bit_order_tag,
    output reg  [7:0] shifted,      // 钩内影子移位结果（与收字逐拍互证）
    output reg        shift_seen,   // 本轮是否已移入过比特
    output wire       pulse_out     // 旁路事件仍透传，不替代次序裁决
);
    reg msb_r;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            msb_r      <= DEFAULT_MSB[0];
            shifted    <= 8'h00;
            shift_seen <= 1'b0;
        end else begin
            // 次序选择寄存一拍，保证接收与影子移位在同一拍看到同一档。
            msb_r <= policy_msb;
            if (shift_en) begin
                if (msb_r) shifted <= {shifted[6:0], bit_in};
                else       shifted <= {bit_in, shifted[7:1]};
                shift_seen <= 1'b1;
            end
        end
    end

    assign msb_first    = msb_r;
    assign bit_order_tag = msb_r;
    assign pulse_out    = shift_en;
endmodule
