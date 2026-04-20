import { Router, Response, NextFunction } from "express";
import { PostService } from "../services/postService";
import { UserRole } from "../models/user";
import { authenticate, requireRole, AuthenticatedRequest } from "../middleware/auth";
import { Logger } from "../utils/logger";

export class PostController {
  public router: Router;
  private service: PostService;
  private logger: Logger;

  constructor(service: PostService) {
    this.service = service;
    this.logger = new Logger("PostController");
    this.router = Router();
    this.registerRoutes();
  }

  private registerRoutes(): void {
    this.router.get("/", this.getPublished.bind(this));
    this.router.get("/summaries", this.getSummaries.bind(this));
    this.router.get("/:id", this.getById.bind(this));
    this.router.get("/author/:authorId", authenticate, this.getByAuthor.bind(this));
    this.router.post("/", authenticate, requireRole(UserRole.Editor), this.create.bind(this));
    this.router.put("/:id", authenticate, this.update.bind(this));
    this.router.post("/:id/publish", authenticate, this.publish.bind(this));
    this.router.delete("/:id", authenticate, this.remove.bind(this));
  }

  private async getPublished(_req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const posts = await this.service.getPublishedPosts();
      res.json({ data: posts, count: posts.length });
    } catch (error) {
      next(error);
    }
  }

  private async getSummaries(_req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const summaries = await this.service.getPostSummaries();
      res.json({ data: summaries });
    } catch (error) {
      next(error);
    }
  }

  private async getById(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const post = await this.service.getPostWithAuthor(req.params.id);
      res.json({ data: post });
    } catch (error) {
      next(error);
    }
  }

  private async getByAuthor(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const posts = await this.service.getPostsByAuthor(req.params.authorId);
      res.json({ data: posts, count: posts.length });
    } catch (error) {
      next(error);
    }
  }

  private async create(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const post = await this.service.createPost(req.body, req.user!.id);
      this.logger.info("Post created via API", { id: post.id });
      res.status(201).json({ data: post });
    } catch (error) {
      next(error);
    }
  }

  private async update(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const post = await this.service.updatePost(req.params.id, req.body, req.user!.id);
      res.json({ data: post });
    } catch (error) {
      next(error);
    }
  }

  private async publish(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      const post = await this.service.publishPost(req.params.id, req.user!.id);
      res.json({ data: post });
    } catch (error) {
      next(error);
    }
  }

  private async remove(req: AuthenticatedRequest, res: Response, next: NextFunction): Promise<void> {
    try {
      await this.service.deletePost(req.params.id, req.user!.id);
      res.status(204).send();
    } catch (error) {
      next(error);
    }
  }
}
