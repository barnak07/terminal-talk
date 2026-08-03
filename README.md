# 💬 TerminalTalk - Concurrent CLI Communication System

A lightweight, concurrent client-server communication system built in C++ that enables real-time messaging directly within the terminal interface. Designed from the ground up to demonstrate network socket programming, multi-threaded concurrency, and asynchronous I/O handling.

![C++](https://img.shields.io/badge/Language-C%2B%2B17-blue.svg)
![Networking](https://img.shields.io/badge/Sockets-POSIX%20%2F%20WinSock2-orange.svg)
![Architecture](https://img.shields.io/badge/Architecture-Client--Server-purple.svg)
![License](https://img.shields.io/badge/License-MIT-brightgreen.svg)

---

## 🚀 Features

* **Multi-Client Concurrent Relayer:** Dedicated thread-per-client server architecture capable of broadcasting incoming messages to all connected sessions simultaneously.
* **Non-Blocking I/O Handling:** Decouples user input reading from network socket listening, preventing UI freeze while awaiting incoming messages.
* **Custom Messaging Protocol:** Lightweight packet structure handling client handshakes, broadcast messaging, and clean socket teardown on disconnect.
* **Cross-Platform Socket Layer:** Compatible with POSIX Sockets (Linux/macOS) and WinSock2 (Windows).
* **Zero External Dependencies:** Implemented purely using native operating system system calls and standard library primitives (`std::thread`, `std::mutex`).

---

## 🛠️ Architecture Overview

```text
               ┌────────────────────────┐
               │   TerminalTalk Server  │
               │   (Port Listener &     │
               │   Message Dispatcher)  │
               └───────────┬────────────┘
                           │
       ┌───────────────────┼───────────────────┐
       │ TCP               │ TCP               │ TCP
       ▼                   ▼                   ▼
┌──────────────┐    ┌──────────────┐    ┌──────────────┐
│  Client #1   │    │  Client #2   │    │  Client #3   │
│ (Terminal A) │    │ (Terminal B) │    │ (Terminal C) │
└──────────────┘    └──────────────┘    └──────────────┘


terminal-talk/
├── src/
│   ├── server.cpp       # Multi-threaded TCP server & dispatcher
│   └── client.cpp       # CLI client & asynchronous message receiver
├── CMakeLists.txt       # Cross-platform CMake configuration
└── README.md            # Documentation
