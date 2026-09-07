import { UserService } from "./File_02";
import { db } from "./File_04";

// File_01: User profile handler - mostly good code with minor issues
export class UserProfileHandler {
  private userService: UserService;

  constructor(userService: UserService) {
    this.userService = userService;
  }

  // BUG: potential null pointer - user could be null
  async getProfile(userId: string) {
    const user = await this.userService.findById(userId);
    return user.name; // null pointer if user not found
  }

  // STYLE: inconsistent naming
  async FetchUserData(user_id: string) {
    return this.userService.findById(user_id);
  }

  async validateEmail(email: string): Promise<boolean> {
    const re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    return re.test(email);
  }
}
