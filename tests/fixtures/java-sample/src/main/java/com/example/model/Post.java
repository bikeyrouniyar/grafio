package com.example.model;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

/**
 * Represents a blog post authored by a User.
 */
public class Post {

    private Long id;
    private String title;
    private String content;
    private User author;
    private LocalDateTime publishedAt;
    private boolean draft;
    private List<String> tags;

    public Post() {
        this.draft = true;
        this.tags = new ArrayList<>();
        this.publishedAt = LocalDateTime.now();
    }

    public Post(String title, String content, User author) {
        this();
        this.title = title;
        this.content = content;
        this.author = author;
    }

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }

    public String getTitle() { return title; }
    public void setTitle(String title) { this.title = title; }

    public String getContent() { return content; }
    public void setContent(String content) { this.content = content; }

    public User getAuthor() { return author; }
    public void setAuthor(User author) { this.author = author; }

    public LocalDateTime getPublishedAt() { return publishedAt; }
    public void setPublishedAt(LocalDateTime publishedAt) { this.publishedAt = publishedAt; }

    public boolean isDraft() { return draft; }
    public void setDraft(boolean draft) { this.draft = draft; }

    public List<String> getTags() { return tags; }
    public void setTags(List<String> tags) { this.tags = tags; }

    public void publish() {
        this.draft = false;
        this.publishedAt = LocalDateTime.now();
    }

    public boolean isAuthoredBy(User user) {
        return this.author != null && this.author.equals(user);
    }

    public boolean canBeEditedBy(User user) {
        return isAuthoredBy(user) || user.canModerate();
    }

    public String getSummary() {
        if (content == null || content.length() <= 100) {
            return content;
        }
        return content.substring(0, 100) + "...";
    }

    @Override
    public boolean equals(Object o) {
        if (this == o) return true;
        if (o == null || getClass() != o.getClass()) return false;
        Post post = (Post) o;
        return Objects.equals(id, post.id);
    }

    @Override
    public int hashCode() {
        return Objects.hash(id);
    }
}
