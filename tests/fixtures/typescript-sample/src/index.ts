import { createApp } from "./app";
import { Logger, LogLevel } from "./utils/logger";

const logger = new Logger("Main");

const PORT = parseInt(process.env.PORT || "3000", 10);
const LOG_LEVEL = process.env.LOG_LEVEL || "info";

function configureLogging(): void {
  const levelMap: Record<string, LogLevel> = {
    debug: LogLevel.Debug,
    info: LogLevel.Info,
    warn: LogLevel.Warn,
    error: LogLevel.Error,
  };

  const level = levelMap[LOG_LEVEL.toLowerCase()];
  if (level !== undefined) {
    Logger.setLevel(level);
  }
}

async function main(): Promise<void> {
  configureLogging();
  logger.info("Starting server", { port: PORT, logLevel: LOG_LEVEL });

  const app = createApp();

  app.listen(PORT, () => {
    logger.info(`Server listening on port ${PORT}`);
  });

  process.on("SIGTERM", () => {
    logger.info("SIGTERM received, shutting down gracefully");
    process.exit(0);
  });

  process.on("SIGINT", () => {
    logger.info("SIGINT received, shutting down gracefully");
    process.exit(0);
  });

  process.on("unhandledRejection", (reason: unknown) => {
    logger.error("Unhandled rejection", reason instanceof Error ? reason : new Error(String(reason)));
  });
}

main().catch((error) => {
  logger.error("Failed to start server", error instanceof Error ? error : new Error(String(error)));
  process.exit(1);
});
