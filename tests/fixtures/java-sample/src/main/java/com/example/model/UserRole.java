package com.example.model;

/**
 * Enumeration of user roles within the system.
 */
public enum UserRole {
    ADMIN("Administrator", 100),
    MODERATOR("Moderator", 50),
    USER("Standard User", 10),
    GUEST("Guest", 1);

    private final String displayName;
    private final int permissionLevel;

    UserRole(String displayName, int permissionLevel) {
        this.displayName = displayName;
        this.permissionLevel = permissionLevel;
    }

    public String getDisplayName() {
        return displayName;
    }

    public int getPermissionLevel() {
        return permissionLevel;
    }

    public boolean canModerate() {
        return this.permissionLevel >= MODERATOR.permissionLevel;
    }

    public boolean isPrivileged() {
        return this == ADMIN || this == MODERATOR;
    }

    public static UserRole fromString(String value) {
        for (UserRole role : values()) {
            if (role.name().equalsIgnoreCase(value)) {
                return role;
            }
        }
        throw new IllegalArgumentException("Unknown role: " + value);
    }
}
