import { db } from "./File_04";

// File_12: Report service - LATE FILE
export class ReportService {
  async generateReport(userId: string) {
    // CRITICAL BUG: SQL injection
    const sql = `SELECT * FROM reports WHERE user_id = '${userId}'`;
    return db.query(sql); // SQL injection - missed in single-pass
  }

  async getReport(reportId: string) {
    const report = await db.query("SELECT * FROM reports WHERE id = ?", [reportId]);
    // CRITICAL BUG: null pointer
    return report.data; // null pointer if report is null
  }

  async exportData(format: string) {
    // BUG: path traversal - user controls file path
    const fs = await import("fs");
    return fs.readFileSync(`/exports/${format}/data.csv`, "utf-8"); // path traversal
  }

  // SECURITY: sensitive data in logs
  async logReport(report: any) {
    console.log(`Report: ${JSON.stringify(report)}`); // may contain PII
  }
}
