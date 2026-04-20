import { Post, CreatePostDto, UpdatePostDto, PostStatus } from "../models/post";
import { Repository } from "./userRepository";
import { Logger } from "../utils/logger";
import { v4 as uuidv4 } from "uuid";

export class PostRepository implements Repository<Post> {
  private posts: Map<string, Post> = new Map();
  private logger = new Logger("PostRepository");

  async findById(id: string): Promise<Post | null> {
    this.logger.debug("Finding post by id", { id });
    return this.posts.get(id) || null;
  }

  async findAll(): Promise<Post[]> {
    this.logger.debug("Finding all posts");
    return Array.from(this.posts.values());
  }

  async findByAuthor(authorId: string): Promise<Post[]> {
    return Array.from(this.posts.values()).filter((p) => p.authorId === authorId);
  }

  async findByStatus(status: PostStatus): Promise<Post[]> {
    return Array.from(this.posts.values()).filter((p) => p.status === status);
  }

  async findByTag(tag: string): Promise<Post[]> {
    return Array.from(this.posts.values()).filter((p) => p.tags.includes(tag));
  }

  async create(dto: CreatePostDto): Promise<Post> {
    const now = new Date();
    const post: Post = {
      id: uuidv4(),
      title: dto.title,
      content: dto.content,
      authorId: dto.authorId,
      status: PostStatus.Draft,
      tags: dto.tags ?? [],
      createdAt: now,
      updatedAt: now,
    };
    this.posts.set(post.id, post);
    this.logger.info("Created post", { id: post.id, title: post.title });
    return post;
  }

  async update(id: string, dto: UpdatePostDto): Promise<Post | null> {
    const existing = this.posts.get(id);
    if (!existing) {
      this.logger.warn("Post not found for update", { id });
      return null;
    }
    const updated: Post = {
      ...existing,
      ...dto,
      updatedAt: new Date(),
      publishedAt:
        dto.status === PostStatus.Published && !existing.publishedAt
          ? new Date()
          : existing.publishedAt,
    };
    this.posts.set(id, updated);
    this.logger.info("Updated post", { id });
    return updated;
  }

  async delete(id: string): Promise<boolean> {
    const existed = this.posts.has(id);
    this.posts.delete(id);
    if (existed) {
      this.logger.info("Deleted post", { id });
    }
    return existed;
  }

  async countByAuthor(authorId: string): Promise<number> {
    const posts = await this.findByAuthor(authorId);
    return posts.length;
  }
}
