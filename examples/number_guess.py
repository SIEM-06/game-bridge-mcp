"""A tiny terminal game used to demo and test the terminal bridge.

Run it yourself:  python examples/number_guess.py
"""

import random
import sys

seed = int(sys.argv[1]) if len(sys.argv) > 1 else None
secret = random.Random(seed).randint(1, 100)
print("I am thinking of a number between 1 and 100.")
tries = 0
while True:
    try:
        raw = input("Your guess: ")
    except EOFError:
        break
    if not raw.strip().isdigit():
        print("Please type a whole number.")
        continue
    tries += 1
    guess = int(raw)
    if guess < secret:
        print("Higher.")
    elif guess > secret:
        print("Lower.")
    else:
        print(f"Correct! You needed {tries} tries.")
        break
