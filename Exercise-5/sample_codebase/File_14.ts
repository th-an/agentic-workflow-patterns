import { NotificationService } from "./File_09";
import { db } from "./File_04";

// File_14: Analytics service - LATE FILE with cross-file data flow issue
export class AnalyticsService {
  // DATA FLOW ISSUE: consumes data from File_12 but expects different schema
  async analyzeReports() {
    const reports = await db.query("SELECT * FROM reports");
    // BUG: assumes reports have .value but File_12 stores as .data
    return reports.map((r: any) => r.value * 2); // wrong field - data flow inconsistency
  }

  async trackEvent(userId: string, event: string) {
    // CRITICAL BUG: SQL injection
    const sql = `INSERT INTO events (user_id, event) VALUES ('${userId}', '${event}')`;
    return db.query(sql); // SQL injection
  }

  async getAnalytics(userId: string) {
    const data = await db.query("SELECT * FROM analytics WHERE user_id = ?", [userId]);
    // CRITICAL BUG: null pointer
    return data.metrics; // null pointer if data is null
  }

  // API CONSISTENCY: uses different error handling than File_06 and File_08
  async handleEvent(payload: any) {
    throw new Error(`Unhandled event: ${payload.type}`); // inconsistent with silent catch in File_08
  }

  // PATTERN: inefficient-forEach again - same pattern for cross-file consistency check
  async processEvents(events: any[]) {
    events.forEach(event => this.trackEvent(event.userId, event.type)); // PATTERN: inefficient-forEach
  }
}
