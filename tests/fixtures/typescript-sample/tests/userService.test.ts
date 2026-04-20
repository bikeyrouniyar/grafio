import { UserService, NotFoundError, DuplicateError } from "../src/services/userService";
import { UserRepository } from "../src/repositories/userRepository";
import { UserRole, User } from "../src/models/user";
import { ValidationError } from "../src/utils/validator";

describe("UserService", () => {
  let service: UserService;
  let repository: UserRepository;

  beforeEach(() => {
    repository = new UserRepository();
    service = new UserService(repository);
  });

  describe("createUser", () => {
    it("should create a user with valid data", async () => {
      const user = await service.createUser({
        email: "alice@example.com",
        name: "Alice Smith",
        role: UserRole.Editor,
      });

      expect(user.id).toBeDefined();
      expect(user.email).toBe("alice@example.com");
      expect(user.name).toBe("Alice Smith");
      expect(user.role).toBe(UserRole.Editor);
    });

    it("should default to Viewer role", async () => {
      const user = await service.createUser({
        email: "bob@example.com",
        name: "Bob Jones",
      });

      expect(user.role).toBe(UserRole.Viewer);
    });

    it("should reject invalid email", async () => {
      await expect(
        service.createUser({ email: "not-an-email", name: "Test" })
      ).rejects.toThrow(ValidationError);
    });

    it("should reject duplicate email", async () => {
      await service.createUser({ email: "dupe@example.com", name: "First" });

      await expect(
        service.createUser({ email: "dupe@example.com", name: "Second" })
      ).rejects.toThrow(DuplicateError);
    });

    it("should reject empty name", async () => {
      await expect(
        service.createUser({ email: "valid@example.com", name: "" })
      ).rejects.toThrow(ValidationError);
    });
  });

  describe("getUser", () => {
    it("should return a user by id", async () => {
      const created = await service.createUser({
        email: "get@example.com",
        name: "Get Test",
      });

      const found = await service.getUser(created.id);
      expect(found.email).toBe("get@example.com");
    });

    it("should throw NotFoundError for missing user", async () => {
      await expect(service.getUser("nonexistent-id")).rejects.toThrow(NotFoundError);
    });
  });

  describe("updateUser", () => {
    let existingUser: User;

    beforeEach(async () => {
      existingUser = await service.createUser({
        email: "update@example.com",
        name: "Update Test",
      });
    });

    it("should update user name", async () => {
      const updated = await service.updateUser(existingUser.id, { name: "New Name" });
      expect(updated.name).toBe("New Name");
      expect(updated.email).toBe("update@example.com");
    });

    it("should update user email", async () => {
      const updated = await service.updateUser(existingUser.id, { email: "new@example.com" });
      expect(updated.email).toBe("new@example.com");
    });

    it("should reject duplicate email on update", async () => {
      await service.createUser({ email: "taken@example.com", name: "Other" });

      await expect(
        service.updateUser(existingUser.id, { email: "taken@example.com" })
      ).rejects.toThrow(DuplicateError);
    });
  });

  describe("deleteUser", () => {
    it("should delete a user", async () => {
      const user = await service.createUser({ email: "del@example.com", name: "Delete Me" });
      await service.deleteUser(user.id);
      await expect(service.getUser(user.id)).rejects.toThrow(NotFoundError);
    });

    it("should prevent deleting the last admin", async () => {
      const admin = await service.createUser({
        email: "admin@example.com",
        name: "Admin",
        role: UserRole.Admin,
      });

      await expect(service.deleteUser(admin.id)).rejects.toThrow("Cannot delete the last admin");
    });
  });
});
