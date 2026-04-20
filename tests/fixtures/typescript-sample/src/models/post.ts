import { User } from "./user";

export enum PostStatus {
  Draft = "draft",
  Published = "published",
  Archived = "archived",
}

export interface Post {
  id: string;
  title: string;
  content: string;
  authorId: string;
  author?: User;
  status: PostStatus;
  tags: string[];
  createdAt: Date;
  updatedAt: Date;
  publishedAt?: Date;
}

export interface CreatePostDto {
  title: string;
  content: string;
  authorId: string;
  tags?: string[];
}

export interface UpdatePostDto {
  title?: string;
  content?: string;
  tags?: string[];
  status?: PostStatus;
}

export function isPublished(post: Post): boolean {
  return post.status === PostStatus.Published;
}

export function canEdit(post: Post, userId: string): boolean {
  return post.authorId === userId && post.status !== PostStatus.Archived;
}

export function summarize(post: Post, maxLength: number = 100): string {
  if (post.content.length <= maxLength) {
    return post.content;
  }
  return post.content.substring(0, maxLength).trimEnd() + "...";
}
