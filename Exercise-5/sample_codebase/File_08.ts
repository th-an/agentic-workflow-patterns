import { NotificationService } from "./File_09";

// File_08: Notification handler
export class NotificationHandler {
  constructor(private notificationService: NotificationService) {}

  async sendOrderConfirmation(userId: string, orderId: string) {
    // BUG: no await - fire and forget, errors swallowed
    this.notificationService.send(userId, `Order ${orderId} confirmed`);
    return true;
  }

  async sendBulk(notifications: Array<{userId: string; message: string}>) {
    // STYLE: inefficient - sequential instead of parallel
    for (const n of notifications) {
      await this.notificationService.send(n.userId, n.message);
    }
  }

  // BUG: unhandled promise rejection
  async sendWithRetry(userId: string, message: string) {
    this.notificationService.send(userId, message).catch(() => {});
  }
}
