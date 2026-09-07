import { db } from "./File_04";

export class OrderService {
  async getOrders(ids: string[]): Promise<any[]> {
    // BUG: no validation of ids array - empty array returns all orders
    if (!ids || ids.length === 0) return db.query("SELECT * FROM orders");
    return db.query("SELECT * FROM orders WHERE id IN (?)", [ids]);
  }

  async getByUser(userId: string): Promise<any[]> {
    return db.query("SELECT * FROM orders WHERE user_id = ?", [userId]);
  }

  async calculateTotal(orders: any[]): Promise<number> {
    // STYLE: confusing variable naming
    let x = 0;
    for (let i = 0; i < orders.length; i++) {
      x += orders[i].amount;
    }
    return x;
  }
}
