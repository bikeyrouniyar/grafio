export enum UserRole {
  Admin = "admin",
  Editor = "editor",
  Viewer = "viewer",
}

export interface User {
  id: string;
  email: string;
  name: string;
  role: UserRole;
  createdAt: Date;
  updatedAt: Date;
}

export interface CreateUserDto {
  email: string;
  name: string;
  role?: UserRole;
}

export interface UpdateUserDto {
  email?: string;
  name?: string;
  role?: UserRole;
}

export function isAdmin(user: User): boolean {
  return user.role === UserRole.Admin;
}

export function hasEditPermission(user: User): boolean {
  return user.role === UserRole.Admin || user.role === UserRole.Editor;
}

export function formatUserDisplay(user: User): string {
  return `${user.name} <${user.email}> [${user.role}]`;
}
