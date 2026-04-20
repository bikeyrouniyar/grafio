import { Router, Response, NextFunction } from "express";
import { UserService } from "../services/userService";
import { UserRole } from "../models/user";
import { authenticate, requireRole, AuthenticatedRequest } from "../middleware/auth";
import { Logger } from "../utils/logger";

export class UserController {
  public router: Router;
  private service: UserService;
  private logger: Logger;

  constructor(service: UserService) {
    this.service = service;
    this.logger = new Logger("UserController");
    this.router = Router();
    this.registerRoutes();
  }

  private registerRoutes(): void {
    this.router.get("/", authenticate, this.getAll.bind(this));
    this.router.get("/:id", authenticate, this.getById.bind(this));
    this.router.post("/", authenticate, requireRole(UserRole.Admin), this.create.bind(this));
    this.router.put("/:id", authenticate, this.update.bind(this));
    this.router.delete("/:id", authenticate, requireRole(UserRole.Admin), this.remove.bind(this));
  }

  private async getAll(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const role = req.query.role as UserRole | undefined;
      const users = role
        ? await this.service.getUsersByRole(role)
        : await this.service.getAllUsers();
      res.json({ data: users, count: users.length });
    } catch (error) {
      next(error);
    }
  }

  private async getById(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const user = await this.service.getUser(req.params.id);
      res.json({ data: user });
    } catch (error) {
      next(error);
    }
  }

  private async create(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const user = await this.service.createUser(req.body);
      this.logger.info("User created via API", { id: user.id });
      res.status(201).json({ data: user });
    } catch (error) {
      next(error);
    }
  }

  private async update(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const user = await this.service.updateUser(req.params.id, req.body);
      res.json({ data: user });
    } catch (error) {
      next(error);
    }
  }

  private async remove(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      await this.service.deleteUser(req.params.id);
      res.status(204).send();
    } catch (error) {
      next(error);
    }
  }
}
