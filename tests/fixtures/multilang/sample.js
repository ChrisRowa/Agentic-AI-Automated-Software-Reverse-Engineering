import { helper } from './utils';

export function calculateTotal(items) {
    let total = 0;
    for (const item of items) {
        total += item.price;
    }
    return helper(total);
}

export class OrderService {
    constructor(db) {
        this.db = db;
    }

    processOrder(order) {
        return this.db.save(order);
    }
}
