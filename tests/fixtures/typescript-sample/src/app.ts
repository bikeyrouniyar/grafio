import express, { Application } from "express";
import { UserController } from "./controllers/userController";
import { PostController } from "./controllers/postController";
import { UserService } from "./services/userService";
import { PostService } from "./services/postService";
import { UserRepository } from "./repositories/userRepository";
import { PostRepository } from "./repositories/postRepository";
import { errorHandler, notFoundHandler } from "./middleware/errorHandler";
import { Logger } from "./utils/logger";

const logger = new Logger("App");

export function createApp(): Application {
  const app = express();

  app.use(express.json());
  app.use(express.urlencoded({ extended: true }));

  app.use((req, _res, next) => {
    logger.info(`${req.method} ${req.path}`, {
      query: req.query,
      ip: req.ip,
    });
    next();
  });

  const userRepository = new UserRepository();
  const postRepository = new PostRepository();

  const userService = new UserService(userRepository);
  const postService = new PostService(postRepository, userService);

  const userController = new UserController(userService);
  const postController = new PostController(postService);

  app.use("/api/users", userController.router);
  app.use("/api/posts", postController.router);

  app.get("/health", (_req, res) => {
    res.json({ status: "ok", timestamp: new Date().toISOString() });
  });

  app.use(notFoundHandler);
  app.use(errorHandler);

  logger.info("Application initialized");
  return app;
}
