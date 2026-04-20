export enum LogLevel {
  Debug = 0,
  Info = 1,
  Warn = 2,
  Error = 3,
}

export class Logger {
  private context: string;
  private static level: LogLevel = LogLevel.Info;

  constructor(context: string) {
    this.context = context;
  }

  static setLevel(level: LogLevel): void {
    Logger.level = level;
  }

  private format(level: string, message: string, meta?: Record<string, unknown>): string {
    const timestamp = new Date().toISOString();
    const base = `[${timestamp}] [${level}] [${this.context}] ${message}`;
    if (meta) {
      return `${base} ${JSON.stringify(meta)}`;
    }
    return base;
  }

  debug(message: string, meta?: Record<string, unknown>): void {
    if (Logger.level <= LogLevel.Debug) {
      console.debug(this.format("DEBUG", message, meta));
    }
  }

  info(message: string, meta?: Record<string, unknown>): void {
    if (Logger.level <= LogLevel.Info) {
      console.info(this.format("INFO", message, meta));
    }
  }

  warn(message: string, meta?: Record<string, unknown>): void {
    if (Logger.level <= LogLevel.Warn) {
      console.warn(this.format("WARN", message, meta));
    }
  }

  error(message: string, error?: Error, meta?: Record<string, unknown>): void {
    if (Logger.level <= LogLevel.Error) {
      const enriched = { ...meta, stack: error?.stack };
      console.error(this.format("ERROR", message, enriched));
    }
  }
}
