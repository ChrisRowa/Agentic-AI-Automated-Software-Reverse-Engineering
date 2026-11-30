package com.example.service;

import java.util.List;
import java.util.ArrayList;

public class PaymentProcessor {
    private String gatewayUrl;
    private int timeoutMs;

    public PaymentProcessor(String gatewayUrl, int timeoutMs) {
        this.gatewayUrl = gatewayUrl;
        this.timeoutMs = timeoutMs;
    }

    public boolean processTransaction(String accountId, double amount) {
        if (amount <= 0.0) {
            return false;
        }
        return executePayment(accountId, amount);
    }

    private boolean executePayment(String accountId, double amount) {
        return true;
    }
}
