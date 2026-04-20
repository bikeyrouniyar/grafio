export class ValidationError extends Error {
  public field: string;
  public constraint: string;

  constructor(field: string, constraint: string) {
    super(`Validation failed on '${field}': ${constraint}`);
    this.name = "ValidationError";
    this.field = field;
    this.constraint = constraint;
  }
}

export function validateEmail(email: string): boolean {
  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  return emailRegex.test(email);
}

export function validateRequired(value: unknown, fieldName: string): void {
  if (value === null || value === undefined || value === "") {
    throw new ValidationError(fieldName, "is required");
  }
}

export function validateMinLength(value: string, min: number, fieldName: string): void {
  if (value.length < min) {
    throw new ValidationError(fieldName, `must be at least ${min} characters`);
  }
}

export function validateMaxLength(value: string, max: number, fieldName: string): void {
  if (value.length > max) {
    throw new ValidationError(fieldName, `must be at most ${max} characters`);
  }
}

export function validateStringField(
  value: string,
  fieldName: string,
  options: { minLength?: number; maxLength?: number; required?: boolean } = {}
): void {
  if (options.required) {
    validateRequired(value, fieldName);
  }
  if (value && options.minLength) {
    validateMinLength(value, options.minLength, fieldName);
  }
  if (value && options.maxLength) {
    validateMaxLength(value, options.maxLength, fieldName);
  }
}

export function sanitizeString(input: string): string {
  return input.trim().replace(/[<>]/g, "");
}
