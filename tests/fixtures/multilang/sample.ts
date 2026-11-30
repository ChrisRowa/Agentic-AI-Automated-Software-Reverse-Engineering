import { User } from './models';

export interface AuthResponse {
    token: string;
    expiresIn: number;
}

export class AuthService {
    private secret: string;

    constructor(secret: string) {
        this.secret = secret;
    }

    public async login(user: User): Promise<AuthResponse> {
        return {
            token: "valid_token",
            expiresIn: 3600
        };
    }
}
