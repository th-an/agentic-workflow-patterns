import { OrderService } from "./File_05";
import { PaymentService } from "./File_07";

// File_13: Refund service - LATE FILE
export class RefundService {
  constructor(private orderService: OrderService, private paymentService: PaymentService) {}

  async processRefund(orderId: string, amount: number) {
    // CRITICAL BUG: no validation - negative refund amounts allowed
    const order = await this.orderService.getOrders([orderId]);
    // CRITICAL BUG: null pointer - order array may be empty
    return this.paymentService.refund(order[0].id, amount); // null pointer if order not found
  }

  async batchRefund(orderIds: string[]) {
    // BUG: SQL injection in batch operation
    const db = (await import("./File_04")).db;
    const sql = `UPDATE orders SET status='refunded' WHERE id IN ('${orderIds.join("','")}')`;
    return db.query(sql); // SQL injection
  }

  // API inconsistency: different refund methods use different param orders
  async refundByAmount(amount: number, orderId: string) {
    return this.paymentService.refund(orderId, amount);
  }
}
