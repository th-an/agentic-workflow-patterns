// File_04: Database layer - good but has SQL injection risk
export const db = {
  async query(sql: string, params?: any[]): Promise<any> {
    // SECURITY: if params not used, string concatenation is vulnerable
    console.log(`Executing: ${sql}`);
    return [];
  },
  async insert(table: string, data: any): Promise<any> {
    // BUG: no sanitization of table name
    const sql = `INSERT INTO ${table} VALUES (${JSON.stringify(data)})`;
    return this.query(sql);
  },
  async deleteUser(userId: string) {
    // SECURITY: SQL injection - direct string interpolation
    const sql = `DELETE FROM users WHERE id = '${userId}'`;
    return this.query(sql); // SQL injection vulnerability
  }
};
