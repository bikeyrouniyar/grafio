import { Request, Response, NextFunction } from "express";
import { Logger } from "../utils/logger";
import { ValidationError } from "../utils/validator";
import { NotFoundError } from "../services/userService";
import { ForbiddenError } from "../services/postService";

const logger = new Logger("ErrorHandler");

export interface ApiError {
  status: number;
  error: string;
  details?: string;
}

function mapErrorToStatus(error: Error): ApiError {
  if (error instanceof ValidationError) {
    return {
      status: 400,
      error: "Validation Error",
      details: error.message,
    };
  }

  if (error instanceof NotFoundError) {
    return {
      status: 404,
      error: "Not Found",
      details: error.message,
    };
  }

  if (error instanceof ForbiddenError) {
    return {
      status: 403,
      error: "Forbidden",
      details: error.message,
    };
  }

  return {
    status: 500,
    error: "Internal Server Error",
  };
}

export function errorHandler(
  err: Error,
  req: Request,
  res: Response,
  _next: NextFunction
): void {
  const apiError = mapErrorToStatus(err);

  if (apiError.status >= 500) {
    logger.error("Unhandled error", err, {
      method: req.method,
      path: req.path,
    });
  } else {
    logger.warn(`Client error: ${err.message}`, {
      method: req.method,
      path: req.path,
      status: apiError.status,
    });
  }

  res.status(apiError.status).json({
    error: apiError.error,
    message: apiError.details,
  });
}

export function notFoundHandler(req: Request, res: Response): void {
  logger.debug("Route not found", { method: req.method, path: req.path });
  res.status(404).json({
    error: "Not Found",
    message: `Route ${req.method} ${req.path} not found`,
  });
}
