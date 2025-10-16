#define IR_SENSOR 2
#define R 6
#define G 5
#define B 4
#define R_S A0
#define C_S A1
#define L_S A2
#define BUZZER 7
#define RM_1 12
#define RM_2 13
#define LM_1 8
#define LM_2 9
#define RM_E 10
#define LM_E 11

const int SENSOR_LIMIT = 400;
const int TURN_DELAY = 50;
const int FORWARD_SPEED = 150;
const int TURN_SPEED = 100;
const int NODE_THRESHOLD = 600; // Adjust this value based on your sensor readings for nodes
const int NODE_TURN_TIME = 500; // Time to turn at a node, adjust as needed

bool r_s, c_s, l_s;
String sensor;
bool is_node = false;

// Function prototypes
void set_speed(int l_v, int r_v);
void forward();
void reverse();
void halt();
void turn_right();
void turn_left();
void sensor_check();
void set_led(bool r, bool b);
void leds_off();
void line_follow();

// Define leds_off() function before it's used in setup()
void leds_off() {
  digitalWrite(R, HIGH);
  digitalWrite(G, HIGH);
  digitalWrite(B, HIGH);
}

void setup() {
  Serial.begin(9600);
  pinMode(IR_SENSOR, INPUT);
  pinMode(BUZZER, OUTPUT);
  pinMode(R, OUTPUT);
  pinMode(G, OUTPUT);
  pinMode(B, OUTPUT);
  pinMode(RM_1, OUTPUT);
  pinMode(RM_2, OUTPUT);
  pinMode(LM_1, OUTPUT);
  pinMode(LM_2, OUTPUT);
  leds_off();
  set_speed(FORWARD_SPEED, FORWARD_SPEED);
}

void set_speed(int l_v, int r_v) {
  analogWrite(LM_E, l_v);
  analogWrite(RM_E, r_v);
}

void forward() {
  digitalWrite(LM_1, LOW);
  digitalWrite(LM_2, HIGH);
  digitalWrite(RM_1, HIGH);
  digitalWrite(RM_2, LOW);
}

void reverse() {
  digitalWrite(LM_1, HIGH);
  digitalWrite(LM_2, LOW);
  digitalWrite(RM_1, LOW);
  digitalWrite(RM_2, HIGH);
}

void halt() {
  digitalWrite(LM_1, LOW);
  digitalWrite(LM_2, LOW);
  digitalWrite(RM_1, LOW);
  digitalWrite(RM_2, LOW);
}

void turn_right() {
  set_speed(FORWARD_SPEED, TURN_SPEED);
  digitalWrite(LM_1, LOW);
  digitalWrite(LM_2, HIGH);
  digitalWrite(RM_1, LOW);
  digitalWrite(RM_2, HIGH);
}

void turn_left() {
  set_speed(TURN_SPEED, FORWARD_SPEED);
  digitalWrite(LM_1, HIGH);
  digitalWrite(LM_2, LOW);
  digitalWrite(RM_1, HIGH);
  digitalWrite(RM_2, LOW);
}

void sensor_check() {
  r_s = analogRead(R_S) > SENSOR_LIMIT;
  c_s = analogRead(C_S) > SENSOR_LIMIT;
  l_s = analogRead(L_S) > SENSOR_LIMIT;
  sensor = String(l_s) + String(c_s) + String(r_s);
  
  // Check if all sensors detect black (potential node)
  is_node = (analogRead(R_S) > NODE_THRESHOLD) && 
            (analogRead(C_S) > NODE_THRESHOLD) && 
            (analogRead(L_S) > NODE_THRESHOLD);
  
  Serial.println(sensor + " Node: " + String(is_node));
}

void handle_node() {
  halt();
  digitalWrite(BUZZER, HIGH);
  delay(200);
  digitalWrite(BUZZER, LOW);
  
  // Randomly choose to turn left or right at the node
  if (random(2) == 0) {
    turn_left();
  } else {
    turn_right();
  }
  delay(NODE_TURN_TIME);
  halt();
  
  // Move forward slightly to leave the node
  forward();
  delay(100);
  halt();
}

void set_led(bool r, bool g, bool b) {
  digitalWrite(R, !r);
  digitalWrite(G, !g);
  digitalWrite(B, !b);
}

void line_follow() {
  sensor_check();
  if (is_node) {
    set_led(true, true, true); // White
    handle_node();
  } else if (sensor == "010" || sensor == "011" || sensor == "110") {
    set_led(false, true, false); // Green
    set_speed(FORWARD_SPEED, FORWARD_SPEED);
    forward();
  } else if (sensor == "001" || sensor == "101") {
    set_led(false, false, true); // Blue
    turn_right();
  } else if (sensor == "100" || sensor == "101") {
    set_led(true, false, false); // Red
    turn_left();
  } else if (sensor == "111") {
    // All white, stop the car and search for a line
    set_led(true, true, true); // White
    halt();
    search_for_line();
  } else {
    // Unexpected sensor reading, stop the car
    set_led(true, true, true); // White
    halt();
  }
}

void search_for_line() {
  int search_direction = 1; // 1 for right, -1 for left
  int search_time = 0;
  const int MAX_SEARCH_TIME = 2000; // Maximum search time in milliseconds
  
  while (sensor == "111" && search_time < MAX_SEARCH_TIME) {
    if (search_direction == 1) {
      turn_right();
    } else {
      turn_left();
    }
    delay(50);
    search_time += 50;
    sensor_check();
    
    if (search_time % 500 == 0) {
      // Change direction every 500ms
      search_direction *= -1;
    }
  }
  
  if (search_time >= MAX_SEARCH_TIME) {
    // If line not found, stop the robot
    halt();
  }
}

void loop() {
  line_follow();
  delay(TURN_DELAY);
}