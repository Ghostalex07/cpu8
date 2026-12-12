// ============================================================================
//  dma.v - Area-efficient 8-bit DMA engine (block copy)
//
//  Copies `len` bytes from RAM[src] to RAM[dst] with memmove semantics.  The
//  operands are the CPU registers A/B/C, which stay stable while the CPU is
//  stalled in S_DMA_WAIT; the engine only latches the current source pointer
//  and a one-byte data buffer.
//
//  Timing: 2 clock cycles per byte on this RAM, which registers its read on
//  the FALLING edge (the data is available in the same cycle as the address):
//    S_SETUP: present the read address, capture the byte on the next posedge.
//    S_WRITE: present the write address/data; the next posedge commits it.
//
//  The destination address is `src_ptr + (dst_in - src_in)`, because both
//  pointers move together; this needs one adder instead of a second counter.
//
//  Overlapping ranges behave like memmove: the copy walks backwards when the
//  destination starts inside the forward source window (delta = dst - src,
//  modulo 256, is smaller than len), so the source bytes are read before they
//  are overwritten.  Otherwise it copies forward.
//
//  `len_in == 0` means "no transfer": the engine pulses `done` immediately so
//  the CPU resumes without waiting.
// ============================================================================
`timescale 1ns / 1ps
`default_nettype none

module dma (
    input wire clk,
    input wire rst,

    input  wire       start,
    input  wire [7:0] src_in,
    input  wire [7:0] dst_in,
    input  wire [7:0] len_in,
    output wire       busy,
    output reg        done,

    output wire [7:0] mem_addr,
    output wire       mem_we,
    output wire [7:0] mem_wdata,
    input  wire [7:0] mem_rdata
);

  localparam [1:0] S_IDLE = 2'd0;
  localparam [1:0] S_SETUP = 2'd1;  // present read address, capture at posedge
  localparam [1:0] S_WRITE = 2'd2;  // present write address/data

  reg  [1:0] state;
  reg  [7:0] ptr;  // current source address
  reg  [7:0] byte_buf;
  reg  [7:0] terminal_r;  // last source address to copy, latched at start
  reg        backwards_r;  // walk addresses down (overlapping copy)

  // The CPU keeps A/B/C stable while it is stalled in S_DMA_WAIT, so the
  // destination offset can be recomputed every cycle.  Only the loop bound and
  // direction are latched, which keeps the engine small.
  wire [7:0] delta = dst_in - src_in;
  wire       backwards = (delta < len_in);
  wire [7:0] src_end = src_in + len_in - 8'd1;
  wire [7:0] terminal = backwards ? src_in : src_end;
  wire [7:0] dst_ptr = ptr + delta;
  wire [7:0] next_ptr = backwards_r ? ptr - 8'd1 : ptr + 8'd1;

  assign busy = (state != S_IDLE);

  assign mem_addr  = (state == S_SETUP) ? ptr :
                     (state == S_WRITE) ? dst_ptr : 8'h00;
  assign mem_we    = (state == S_WRITE);
  assign mem_wdata = byte_buf;

  always @(posedge clk) begin
    if (rst) begin
      state       <= S_IDLE;
      done        <= 1'b0;
      ptr         <= 8'h00;
      byte_buf    <= 8'h00;
      terminal_r  <= 8'h00;
      backwards_r <= 1'b0;
    end else begin
      done <= 1'b0;
      case (state)
        S_IDLE: begin
          if (start && (len_in == 8'h00)) begin
            // Zero-length transfer: acknowledge immediately so the CPU does
            // not stall forever waiting for `done`.
            done <= 1'b1;
          end else if (start) begin
            terminal_r  <= terminal;
            backwards_r <= backwards;
            ptr         <= backwards ? src_end : src_in;
            state       <= S_SETUP;
          end
        end

        S_SETUP: begin
          // The RAM registered mem[ptr] on the falling edge of this cycle, so
          // it is valid on this posedge.
          byte_buf <= mem_rdata;
          state    <= S_WRITE;
        end

        S_WRITE: begin
          // This posedge commits mem[dst_ptr] <= byte_buf.
          if (ptr == terminal_r) begin
            done  <= 1'b1;
            state <= S_IDLE;
          end else begin
            ptr   <= next_ptr;
            state <= S_SETUP;
          end
        end

        default: state <= S_IDLE;
      endcase
    end
  end

endmodule

`default_nettype wire
