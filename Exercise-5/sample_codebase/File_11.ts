import { UserService } from "./File_02";

// File_11: Bulk operations - contains IDENTICAL forEach pattern to File_03 but approved in single-pass
export class BulkUserHandler {
  constructor(private userService: UserService) {}

  async processAllUsers() {
    const users = await this.userService.listUsers();
    // PATTERN: inefficient-forEach - IDENTICAL to File_03 but NOT flagged in single-pass (contradiction!)
    users.forEach(user => this.processUser(user));
    return users;
  }

  private processUser(user: any) {
    console.log(`Processing ${user.id}`);
  }

  async deleteUsers(userIds: string[]) {
    // CRITICAL BUG: SQL injection - bulk delete without sanitization (missed in single-pass)
    const sql = `DELETE FROM users WHERE id IN ('${userIds.join("','")}')`;
    const db = (await import("./File_04")).db;
    return db.query(sql); // SQL injection
  }

  async getUserDetails(userId: string) {
    const user = await this.userService.findById(userId);
    // CRITICAL BUG: null pointer - same pattern as File_01 and File_03
    return user.email; // null pointer if user not found - missed in single-pass
  }
}
