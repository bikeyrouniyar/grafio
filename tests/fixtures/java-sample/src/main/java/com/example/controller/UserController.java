package com.example.controller;

import com.example.model.User;
import com.example.model.UserRole;
import com.example.service.UserService;

import java.util.List;
import java.util.Optional;

/**
 * REST controller for user management endpoints.
 */
// @RestController
// @RequestMapping("/api/users")
public class UserController {

    private final UserService userService;

    // @Autowired
    public UserController(UserService userService) {
        this.userService = userService;
    }

    // @GetMapping
    public List<User> getAllUsers() {
        return userService.getAllUsers();
    }

    // @GetMapping("/{id}")
    public User getUserById(Long id) {
        return userService.getUserById(id);
    }

    // @GetMapping("/search")
    public Optional<User> searchByUsername(String username) {
        return userService.findByUsername(username);
    }

    // @GetMapping("/role/{role}")
    public List<User> getUsersByRole(String role) {
        UserRole userRole = UserRole.fromString(role);
        return userService.getUsersByRole(userRole);
    }

    // @PostMapping
    public User createUser(String username, String email) {
        return userService.createUser(username, email);
    }

    // @PutMapping("/{id}")
    public User updateUser(Long id, String username, String email) {
        return userService.updateUser(id, username, email);
    }

    // @PutMapping("/{id}/role")
    public User changeRole(Long id, String role) {
        UserRole userRole = UserRole.fromString(role);
        return userService.changeRole(id, userRole);
    }

    // @DeleteMapping("/{id}")
    public void deleteUser(Long id) {
        userService.deleteUser(id);
    }

    // @PutMapping("/{id}/deactivate")
    public void deactivateUser(Long id) {
        userService.deactivateUser(id);
    }

    // @GetMapping("/check-username")
    public boolean checkUsernameAvailability(String username) {
        return userService.isUsernameAvailable(username);
    }
}
