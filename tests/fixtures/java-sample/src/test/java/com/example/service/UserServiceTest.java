package com.example.service;

import com.example.exception.NotFoundException;
import com.example.model.User;
import com.example.model.UserRole;
import com.example.repository.UserRepository;

import java.util.Arrays;
import java.util.List;
import java.util.Optional;

/**
 * Unit tests for UserServiceImpl.
 * Uses a simple in-memory stub of UserRepository for isolation.
 */
// In a real project these would use @Test annotations from JUnit.
public class UserServiceTest {

    private UserRepository repository;
    private UserServiceImpl userService;

    // @BeforeEach
    public void setUp() {
        repository = new StubUserRepository();
        userService = new UserServiceImpl(repository);
    }

    // @Test
    public void createUser_withValidInput_shouldReturnUser() {
        User result = userService.createUser("alice", "alice@example.com");
        assert result != null;
        assert "alice".equals(result.getUsername());
        assert "alice@example.com".equals(result.getEmail());
        assert result.getRole() == UserRole.USER;
        assert result.isActive();
    }

    // @Test(expected = IllegalArgumentException.class)
    public void createUser_withDuplicateUsername_shouldThrow() {
        userService.createUser("alice", "alice@example.com");
        try {
            userService.createUser("alice", "other@example.com");
            throw new AssertionError("Expected IllegalArgumentException");
        } catch (IllegalArgumentException e) {
            assert e.getMessage().contains("already taken");
        }
    }

    // @Test
    public void getUserById_existingUser_shouldReturnUser() {
        User created = userService.createUser("bob", "bob@example.com");
        User found = userService.getUserById(created.getId());
        assert created.equals(found);
    }

    // @Test(expected = NotFoundException.class)
    public void getUserById_nonExistent_shouldThrow() {
        try {
            userService.getUserById(999L);
            throw new AssertionError("Expected NotFoundException");
        } catch (NotFoundException e) {
            assert "User".equals(e.getResourceType());
        }
    }

    // @Test
    public void changeRole_shouldUpdateRole() {
        User created = userService.createUser("carol", "carol@example.com");
        User updated = userService.changeRole(created.getId(), UserRole.ADMIN);
        assert updated.getRole() == UserRole.ADMIN;
        assert updated.canModerate();
    }

    // @Test
    public void deactivateUser_shouldSetInactive() {
        User created = userService.createUser("dave", "dave@example.com");
        assert created.isActive();
        userService.deactivateUser(created.getId());
        User found = userService.getUserById(created.getId());
        assert !found.isActive();
    }

    // @Test
    public void isUsernameAvailable_shouldReturnCorrectly() {
        assert userService.isUsernameAvailable("newuser");
        userService.createUser("newuser", "new@example.com");
        assert !userService.isUsernameAvailable("newuser");
    }

    /**
     * Simple in-memory stub for testing without a real database.
     */
    private static class StubUserRepository implements UserRepository {
        private final java.util.Map<Long, User> store = new java.util.HashMap<>();
        private long nextId = 1L;

        @Override
        public Optional<User> findById(Long id) {
            return Optional.ofNullable(store.get(id));
        }

        @Override
        public Optional<User> findByUsername(String username) {
            return store.values().stream()
                    .filter(u -> u.getUsername().equals(username))
                    .findFirst();
        }

        @Override
        public Optional<User> findByEmail(String email) {
            return store.values().stream()
                    .filter(u -> u.getEmail().equals(email))
                    .findFirst();
        }

        @Override
        public List<User> findAll() {
            return new java.util.ArrayList<>(store.values());
        }

        @Override
        public List<User> findByRole(UserRole role) {
            return store.values().stream()
                    .filter(u -> u.getRole() == role)
                    .collect(java.util.stream.Collectors.toList());
        }

        @Override
        public List<User> findActiveUsers() {
            return store.values().stream()
                    .filter(User::isActive)
                    .collect(java.util.stream.Collectors.toList());
        }

        @Override
        public User save(User user) {
            if (user.getId() == null) {
                user.setId(nextId++);
            }
            store.put(user.getId(), user);
            return user;
        }

        @Override
        public void deleteById(Long id) {
            store.remove(id);
        }

        @Override
        public boolean existsByUsername(String username) {
            return findByUsername(username).isPresent();
        }

        @Override
        public boolean existsByEmail(String email) {
            return findByEmail(email).isPresent();
        }

        @Override
        public long count() {
            return store.size();
        }
    }
}
