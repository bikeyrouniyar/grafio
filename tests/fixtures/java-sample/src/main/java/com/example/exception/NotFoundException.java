package com.example.exception;

/**
 * Thrown when a requested resource cannot be found.
 */
public class NotFoundException extends RuntimeException {

    private final String resourceType;
    private final Object resourceId;

    public NotFoundException(String resourceType, Object resourceId) {
        super(String.format("%s not found with id: %s", resourceType, resourceId));
        this.resourceType = resourceType;
        this.resourceId = resourceId;
    }

    public NotFoundException(String message) {
        super(message);
        this.resourceType = "Resource";
        this.resourceId = null;
    }

    public String getResourceType() {
        return resourceType;
    }

    public Object getResourceId() {
        return resourceId;
    }

    public static NotFoundException forUser(Long id) {
        return new NotFoundException("User", id);
    }

    public static NotFoundException forPost(Long id) {
        return new NotFoundException("Post", id);
    }
}
