import { User, CreateUserDto, UpdateUserDto, UserRole, isAdmin, formatUserDisplay } from "../models/user";
import { UserRepository } from "../repositories/userRepository";
import { Logger } from "../utils/logger";
import { validateEmail, validateRequired, validateStringField, ValidationError } from "../utils/validator";

export class NotFoundError extends Error {
  constructor(entity: string, id: string) {
    super(`${entity} with id '${id}' not found`);
    this.name = "NotFoundError";
  }
}

export class DuplicateError extends Error {
  constructor(entity: string, field: string, value: string) {
    super(`${entity} with ${field} '${value}' already exists`);
    this.name = "DuplicateError";
  }
}

export class UserService {
  private repository: UserRepository;
  private logger: Logger;

  constructor(repository: UserRepository) {
    this.repository = repository;
    this.logger = new Logger("UserService");
  }

  async getUser(id: string): Promise<User> {
    const user = await this.repository.findById(id);
    if (!user) {
      throw new NotFoundError("User", id);
    }
    this.logger.debug("Retrieved user", { id, display: formatUserDisplay(user) });
    return user;
  }

  async getAllUsers(): Promise<User[]> {
    return this.repository.findAll();
  }

  async getUsersByRole(role: UserRole): Promise<User[]> {
    return this.repository.findByRole(role);
  }

  async createUser(dto: CreateUserDto): Promise<User> {
    validateRequired(dto.email, "email");
    validateRequired(dto.name, "name");
    validateStringField(dto.name, "name", { minLength: 2, maxLength: 100 });

    if (!validateEmail(dto.email)) {
      throw new ValidationError("email", "must be a valid email address");
    }

    const existing = await this.repository.findByEmail(dto.email);
    if (existing) {
      throw new DuplicateError("User", "email", dto.email);
    }

    const user = await this.repository.create(dto);
    this.logger.info("User created", { id: user.id, email: user.email });
    return user;
  }

  async updateUser(id: string, dto: UpdateUserDto): Promise<User> {
    const existing = await this.getUser(id);

    if (dto.email && dto.email !== existing.email) {
      if (!validateEmail(dto.email)) {
        throw new ValidationError("email", "must be a valid email address");
      }
      const duplicate = await this.repository.findByEmail(dto.email);
      if (duplicate) {
        throw new DuplicateError("User", "email", dto.email);
      }
    }

    const updated = await this.repository.update(id, dto);
    this.logger.info("User updated", { id });
    return updated!;
  }

  async deleteUser(id: string): Promise<void> {
    const user = await this.getUser(id);
    if (isAdmin(user)) {
      const admins = await this.repository.findByRole(UserRole.Admin);
      if (admins.length <= 1) {
        throw new Error("Cannot delete the last admin user");
      }
    }
    await this.repository.delete(id);
    this.logger.info("User deleted", { id });
  }
}
