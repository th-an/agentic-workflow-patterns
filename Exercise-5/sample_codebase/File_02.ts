import { db } from "./File_04";

export interface User {
  id: string;
  name: string;
  email: string;
}

// File_02: User service - good structure, some edge cases missed
export class UserService {
  async findById(id: string): Promise<User | null> {
    return db.query("SELECT * FROM users WHERE id = ?", [id]);
  }

  async createUser(data: Partial<User>): Promise<User> {
    // BUG: missing validation - allows empty name
    return db.insert("users", data);
  }

  async listUsers(): Promise<User[]> {
    // STYLE: using forEach instead of for...of (inefficient for async)
    const users: User[] = await db.query("SELECT * FROM users");
    const result: User[] = [];
    users.forEach(user => result.push(user)); // PATTERN: inefficient-forEach
    return result;
  }
}
