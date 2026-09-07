import { db } from "./File_04";

export class PaymentService {
  async charge(orderId: string, amount: number): Promise<any> {
    // BUG: no idempotency key - duplicate charges possible
    return db.query("INSERT INTO payments (order_id, amount) VALUES (?, ?)", [orderId, amount]);
  }

  async getPayment(id: string): Promise<any> {
    return db.query("SELECT * FROM payments WHERE id = ?", [id]);
  }

  async refund(paymentId: string, amount: number): Promise<any> {
    return db.query("UPDATE payments SET status = 'refunded' WHERE id = ?", [paymentId]);
  }

  // SECURITY: API key logged
  async processWithKey(apiKey: string) {
    console.log(`Processing with key: ${apiKey}`); // sensitive data exposure
    return true;
  }
}
