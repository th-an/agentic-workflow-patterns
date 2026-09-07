import { db } from "./File_04";

// File_10: Admin service - LATE FILE - attention dilution: bugs missed in single-pass
export class AdminService {
  async deleteUser(userId: string) {
    // CRITICAL BUG: SQL injection - direct string interpolation (same as File_04 but missed)
    const sql = `DELETE FROM users WHERE id = '${userId}'`;
    return db.query(sql); // SQL injection vulnerability - SHOULD BE CAUGHT
  }

  async getAdminData(adminId: string) {
    const admin = await db.query("SELECT * FROM admins WHERE id = ?", [adminId]);
    // CRITICAL BUG: null pointer - admin could be null, accessing .permissions
    return admin.permissions; // null pointer bug - missed in single-pass
  }

  async listAllUsers() {
    // SECURITY: no authorization check - any caller can list all users
    return db.query("SELECT * FROM users");
  }

  // BUG: hardcoded credentials
  private adminKey = "sk-admin-12345-hardcoded-secret";
}
