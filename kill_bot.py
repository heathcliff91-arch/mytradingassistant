import os
import psutil

def kill_bot_processes():
    current_pid = os.getpid()
    print(f"Current Doctor PID: {current_pid}")
    count = 0
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            cmdline = proc.info['cmdline']
            if cmdline and any('main_bot.py' in s for s in cmdline):
                if proc.info['pid'] != current_pid:
                    print(f"Killing process {proc.info['pid']}: {cmdline}")
                    proc.kill()
                    count += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    print(f"Killed {count} bot processes.")

if __name__ == "__main__":
    kill_bot_processes()
