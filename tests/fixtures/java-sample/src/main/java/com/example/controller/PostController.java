package com.example.controller;

import com.example.model.Post;
import com.example.service.PostService;

import java.util.List;

/**
 * REST controller for blog post endpoints.
 */
// @RestController
// @RequestMapping("/api/posts")
public class PostController {

    private final PostService postService;

    // @Autowired
    public PostController(PostService postService) {
        this.postService = postService;
    }

    // @GetMapping
    public List<Post> getAllPosts() {
        return postService.getAllPosts();
    }

    // @GetMapping("/published")
    public List<Post> getPublishedPosts() {
        return postService.getPublishedPosts();
    }

    // @GetMapping("/{id}")
    public Post getPostById(Long id) {
        return postService.getPostById(id);
    }

    // @GetMapping("/author/{authorId}")
    public List<Post> getPostsByAuthor(Long authorId) {
        return postService.getPostsByAuthor(authorId);
    }

    // @GetMapping("/search")
    public List<Post> searchPosts(String keyword) {
        return postService.searchPosts(keyword);
    }

    // @PostMapping
    public Post createPost(String title, String content, Long authorId) {
        return postService.createPost(title, content, authorId);
    }

    // @PutMapping("/{id}")
    public Post updatePost(Long id, String title, String content, Long editorId) {
        return postService.updatePost(id, title, content, editorId);
    }

    // @PutMapping("/{id}/publish")
    public Post publishPost(Long id, Long editorId) {
        return postService.publishPost(id, editorId);
    }

    // @DeleteMapping("/{id}")
    public void deletePost(Long id) {
        postService.deletePost(id);
    }
}
