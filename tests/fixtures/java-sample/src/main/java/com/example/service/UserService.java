package com.example.service;

import com.example.model.User;
import com.example.model.UserRole;

import java.util.List;
import java.util.Optional;

/**
 * Service interface defining user business operations.
 */
public interface UserService {

    User createUser(String username, String email);

    User getUserById(Long id);

    Optional<User> findByUsername(String username);

    List<User> getAllUsers();

    List<User> getUsersByRole(UserRole role);

    User updateUser(Long id, String username, String email);

    User changeRole(Long id, UserRole newRole);

    void deactivateUser(Long id);

    void deleteUser(Long id);

    boolean isUsernameAvailable(String username);
}
