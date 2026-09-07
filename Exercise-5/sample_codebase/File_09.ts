export class NotificationService {
  async send(userId: string, message: string): Promise<void> {
    // BUG: no validation of userId/message length
    console.log(`Sending to ${userId}: ${message}`);
  }

  async sendEmail(to: string, subject: string, body: string): Promise<void> {
    // SECURITY: email body not sanitized - potential injection
    const email = `To: ${to}\nSubject: ${subject}\n${body}`;
    console.log(email);
  }

  // STYLE: magic numbers
  async delay(ms: number) {
    await new Promise(r => setTimeout(r, 2100));
  }
}
