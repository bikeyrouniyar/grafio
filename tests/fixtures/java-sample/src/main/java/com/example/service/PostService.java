package com.example.service;

import com.example.exception.NotFoundException;
import com.example.model.Post;
import com.example.model.User;
import com.example.repository.PostRepository;

import java.util.List;

/**
 * Service handling blog post operations. Depends on UserService for author resolution.
 */
// @Service
public class PostService {

    private final PostRepository postRepository;
    private final UserService userService;

    // @Autowired
    public PostService(PostRepository postRepository, UserService userService) {
        this.postRepository = postRepository;
        this.userService = userService;
    }

    public Post createPost(String title, String content, Long authorId) {
        User author = userService.getUserById(authorId);
        Post post = new Post(title, content, author);
        return postRepository.save(post);
    }

    public Post getPostById(Long id) {
        return postRepository.findById(id)
                .orElseThrow(() -> NotFoundException.forPost(id));
    }

    public List<Post> getAllPosts() {
        return postRepository.findAll();
    }

    public List<Post> getPostsByAuthor(Long authorId) {
        User author = userService.getUserById(authorId);
        return postRepository.findByAuthor(author);
    }

    public List<Post> getPublishedPosts() {
        return postRepository.findByDraft(false);
    }

    public Post publishPost(Long postId, Long editorId) {
        Post post = getPostById(postId);
        User editor = userService.getUserById(editorId);
        if (!post.canBeEditedBy(editor)) {
            throw new IllegalArgumentException(
                    "User " + editor.getUsername() + " cannot publish this post");
        }
        post.publish();
        return postRepository.save(post);
    }

    public Post updatePost(Long postId, String title, String content, Long editorId) {
        Post post = getPostById(postId);
        User editor = userService.getUserById(editorId);
        if (!post.canBeEditedBy(editor)) {
            throw new IllegalArgumentException(
                    "User " + editor.getUsername() + " cannot edit this post");
        }
        post.setTitle(title);
        post.setContent(content);
        return postRepository.save(post);
    }

    public void deletePost(Long postId) {
        if (postRepository.findById(postId).isEmpty()) {
            throw NotFoundException.forPost(postId);
        }
        postRepository.deleteById(postId);
    }

    public List<Post> searchPosts(String keyword) {
        return postRepository.findByTitleContaining(keyword);
    }
}
