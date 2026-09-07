import { PaymentService } from "./File_07";
import { OrderService } from "./File_05";

// File_06: Payment handler - moderate feedback area
export class PaymentHandler {
  constructor(private paymentService: PaymentService) {}

  async processPayment(orderId: string, amount: number) {
    // BUG: amount not validated - negative amounts possible
    return this.paymentService.charge(orderId, amount);
  }

  async refundPayment(paymentId: string) {
    const payment = await this.paymentService.getPayment(paymentId);
    // BUG: null pointer - payment could be null
    return this.paymentService.refund(payment.id, payment.amount);
  }

  // STYLE: overly complex nesting
  async handleWebhook(payload: any) {
    if (payload) {
      if (payload.type === "payment_success") {
        if (payload.data) {
          if (payload.data.orderId) {
            console.log(`Payment success for ${payload.data.orderId}`);
          }
        }
      }
    }
  }
}
