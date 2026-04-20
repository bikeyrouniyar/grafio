import { Request, Response, NextFunction } from "express";
import { User, UserRole, isAdmin } from "../models/user";
import { Logger } from "../utils/logger";

const logger = new Logger("AuthMiddleware");

export interface AuthenticatedRequest extends Request {
  user?: User;
}

interface TokenPayload {
  userId: string;
  email: string;
  role: UserRole;
}

function decodeToken(token: string): TokenPayload | null {
  try {
    const payload = Buffer.from(token, "base64").toString("utf-8");
    return JSON.parse(payload) as TokenPayload;
  } catch {
    return null;
  }
}

export function authenticate(req: AuthenticatedRequest, res: Response, next: NextFunction): void {
  const authHeader = req.headers.authorization;

  if (!authHeader || !authHeader.startsWith("Bearer ")) {
    logger.warn("Missing or invalid authorization header", { path: req.path });
    res.status(401).json({ error: "Authentication required" });
    return;
  }

  const token = authHeader.substring(7);
  const payload = decodeToken(token);

  if (!payload) {
    logger.warn("Invalid token", { path: req.path });
    res.status(401).json({ error: "Invalid token" });
    return;
  }

  req.user = {
    id: payload.userId,
    email: payload.email,
    name: "",
    role: payload.role,
    createdAt: new Date(),
    updatedAt: new Date(),
  };

  logger.debug("Authenticated request", { userId: payload.userId, path: req.path });
  next();
}

export function requireRole(...roles: UserRole[]) {
  return (req: AuthenticatedRequest, res: Response, next: NextFunction): void => {
    if (!req.user) {
      res.status(401).json({ error: "Authentication required" });
      return;
    }

    if (isAdmin(req.user)) {
      next();
      return;
    }

    if (!roles.includes(req.user.role)) {
      logger.warn("Insufficient permissions", {
        userId: req.user.id,
        required: roles,
        actual: req.user.role,
      });
      res.status(403).json({ error: "Insufficient permissions" });
      return;
    }

    next();
  };
}
