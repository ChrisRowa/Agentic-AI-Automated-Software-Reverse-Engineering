#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BUFFER_SIZE 256

typedef struct {
    char username[64];
    int access_level;
} Account;

int verify_access(const Account *acc, int required_level) {
    if (acc == NULL) {
        return 0;
    }
    return acc->access_level >= required_level;
}

int main(void) {
    Account admin;
    strncpy(admin.username, "admin", sizeof(admin.username) - 1);
    admin.access_level = 10;
    
    int ok = verify_access(&admin, 5);
    printf("Access granted: %d\n", ok);
    return 0;
}
