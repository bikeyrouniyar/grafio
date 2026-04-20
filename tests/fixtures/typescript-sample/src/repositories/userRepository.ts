import { User, CreateUserDto, UpdateUserDto, UserRole } from "../models/user";
import { Logger } from "../utils/logger";
import { v4 as uuidv4 } from "uuid";

export interface Repository<T> {
  findById(id: string): Promise<T | null>;
  findAll(): Promise<T[]>;
  create(data: Partial<T>): Promise<T>;
  update(id: string, data: Partial<T>): Promise<T | null>;
  delete(id: string): Promise<boolean>;
}

export class UserRepository implements Repository<User> {
  private users: Map<string, User> = new Map();
  private logger = new Logger("UserRepository");

  async findById(id: string): Promise<User | null> {
    this.logger.debug("Finding user by id", { id });
    return this.users.get(id) || null;
  }

  async findByEmail(email: string): Promise<User | null> {
    this.logger.debug("Finding user by email", { email });
    for (const user of this.users.values()) {
      if (user.email === email) {
        return user;
      }
    }
    return null;
  }

  async findAll(): Promise<User[]> {
    this.logger.debug("Finding all users");
    return Array.from(this.users.values());
  }

  async findByRole(role: UserRole): Promise<User[]> {
    return Array.from(this.users.values()).filter((u) => u.role === role);
  }

  async create(dto: CreateUserDto): Promise<User> {
    const now = new Date();
    const user: User = {
      id: uuidv4(),
      email: dto.email,
      name: dto.name,
      role: dto.role ?? UserRole.Viewer,
      createdAt: now,
      updatedAt: now,
    };
    this.users.set(user.id, user);
    this.logger.info("Created user", { id: user.id, email: user.email });
    return user;
  }

  async update(id: string, dto: UpdateUserDto): Promise<User | null> {
    const existing = this.users.get(id);
    if (!existing) {
      this.logger.warn("User not found for update", { id });
      return null;
    }
    const updated: User = {
      ...existing,
      ...dto,
      updatedAt: new Date(),
    };
    this.users.set(id, updated);
    this.logger.info("Updated user", { id });
    return updated;
  }

  async delete(id: string): Promise<boolean> {
    const existed = this.users.has(id);
    this.users.delete(id);
    if (existed) {
      this.logger.info("Deleted user", { id });
    }
    return existed;
  }

  async count(): Promise<number> {
    return this.users.size;
  }
}
