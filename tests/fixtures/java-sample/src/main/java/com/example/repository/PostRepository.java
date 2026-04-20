package com.example.repository;

import com.example.model.Post;
import com.example.model.User;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

/**
 * Repository interface for Post persistence operations.
 */
public interface PostRepository {

    Optional<Post> findById(Long id);

    List<Post> findAll();

    List<Post> findByAuthor(User author);

    List<Post> findByDraft(boolean draft);

    List<Post> findPublishedAfter(LocalDateTime dateTime);

    List<Post> findByTitleContaining(String keyword);

    Post save(Post post);

    void deleteById(Long id);

    long count();

    long countByAuthor(User author);
}
