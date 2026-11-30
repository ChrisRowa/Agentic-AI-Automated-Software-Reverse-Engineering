#include <iostream>
#include <string>
#include <vector>

class Vehicle {
protected:
    std::string model;
    int year;

public:
    Vehicle(const std::string &m, int y) : model(m), year(y) {}
    virtual ~Vehicle() = default;
    virtual void start() = 0;
};

class ElectricCar : public Vehicle {
private:
    int batteryLevel;

public:
    ElectricCar(const std::string &m, int y, int battery)
        : Vehicle(m, y), batteryLevel(battery) {}

    void start() override {
        std::cout << "Starting electric motor for " << model << std::endl;
    }

    int getBattery() const {
        return batteryLevel;
    }
};

int computeRange(int battery, int efficiency) {
    return battery * efficiency;
}
