import { Post, CreatePostDto, UpdatePostDto, PostStatus, canEdit, summarize } from "../models/post";
import { hasEditPermission } from "../models/user";
import { PostRepository } from "../repositories/postRepository";
import { UserService, NotFoundError } from "./userService";
import { Logger } from "../utils/logger";
import { validateRequired, validateStringField } from "../utils/validator";

export class ForbiddenError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ForbiddenError";
  }
}

export class PostService {
  private repository: PostRepository;
  private userService: UserService;
  private logger: Logger;

  constructor(repository: PostRepository, userService: UserService) {
    this.repository = repository;
    this.userService = userService;
    this.logger = new Logger("PostService");
  }

  async getPost(id: string): Promise<Post> {
    const post = await this.repository.findById(id);
    if (!post) {
      throw new NotFoundError("Post", id);
    }
    return post;
  }

  async getPostWithAuthor(id: string): Promise<Post> {
    const post = await this.getPost(id);
    const author = await this.userService.getUser(post.authorId);
    return { ...post, author };
  }

  async getPostsByAuthor(authorId: string): Promise<Post[]> {
    await this.userService.getUser(authorId);
    return this.repository.findByAuthor(authorId);
  }

  async getPublishedPosts(): Promise<Post[]> {
    return this.repository.findByStatus(PostStatus.Published);
  }

  async getPostSummaries(): Promise<Array<{ id: string; title: string; summary: string }>> {
    const posts = await this.getPublishedPosts();
    return posts.map((post) => ({
      id: post.id,
      title: post.title,
      summary: summarize(post, 150),
    }));
  }

  async createPost(dto: CreatePostDto, requestingUserId: string): Promise<Post> {
    validateRequired(dto.title, "title");
    validateRequired(dto.content, "content");
    validateStringField(dto.title, "title", { minLength: 3, maxLength: 200 });

    const author = await this.userService.getUser(dto.authorId);
    if (!hasEditPermission(author)) {
      throw new ForbiddenError("User does not have permission to create posts");
    }

    const post = await this.repository.create(dto);
    this.logger.info("Post created", { id: post.id, authorId: dto.authorId });
    return post;
  }

  async updatePost(id: string, dto: UpdatePostDto, requestingUserId: string): Promise<Post> {
    const post = await this.getPost(id);

    if (!canEdit(post, requestingUserId)) {
      const user = await this.userService.getUser(requestingUserId);
      if (!hasEditPermission(user)) {
        throw new ForbiddenError("User does not have permission to edit this post");
      }
    }

    const updated = await this.repository.update(id, dto);
    this.logger.info("Post updated", { id, status: dto.status });
    return updated!;
  }

  async publishPost(id: string, requestingUserId: string): Promise<Post> {
    return this.updatePost(id, { status: PostStatus.Published }, requestingUserId);
  }

  async deletePost(id: string, requestingUserId: string): Promise<void> {
    const post = await this.getPost(id);
    if (post.authorId !== requestingUserId) {
      const user = await this.userService.getUser(requestingUserId);
      if (!hasEditPermission(user)) {
        throw new ForbiddenError("User does not have permission to delete this post");
      }
    }
    await this.repository.delete(id);
    this.logger.info("Post deleted", { id });
  }
}
