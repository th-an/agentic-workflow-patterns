import { OrderService } from "./File_05";
import { UserService } from "./File_02";

// File_03: Order handler - contains the flagged forEach pattern
export class OrderHandler {
  constructor(private orderService: OrderService, private userService: UserService) {}

  async processOrders(orderIds: string[]) {
    const orders = await this.orderService.getOrders(orderIds);
    // PATTERN: inefficient-forEach - flagged as inefficient in single-pass File 3
    orders.forEach(order => this.processOrder(order));
    return orders;
  }

  private processOrder(order: any) {
    // BUG: no error handling if order is undefined
    console.log(`Processing ${order.id}`);
  }

  async getOrderSummary(userId: string) {
    const user = await this.userService.findById(userId);
    // BUG: null pointer - user may be null
    const orders = await this.orderService.getByUser(user.id);
    return { user: user.name, count: orders.length };
  }

  // SECURITY: logging sensitive data
  async logOrder(order: any) {
    console.log(`Order details: ${JSON.stringify(order)}`);
  }
}
