## Purpose

Prevents cached page fragments from leaking one user's data (bookshelf, username) or language to another user.

## ADDED Requirements

### Requirement: Per-user cached fragments
Cached page fragments that contain user-specific data SHALL be cached per user and per language.

#### Scenario: Two users open the main page
- **WHEN** user A opens the main page and then user B opens it within the cache lifetime
- **THEN** user B sees only their own bookshelf and username

#### Scenario: Language switch
- **WHEN** the same page is requested with `Accept-Language: ru` and then `Accept-Language: en`
- **THEN** each response is rendered in the requested language
