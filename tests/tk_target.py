from __future__ import annotations

import tkinter as tk

sample = (
    "Serendipity is the occurrence of happy or beneficial events by chance. "
    "The researchers described the discovery as pure serendipity."
)
root = tk.Tk()
root.title("ShiciSelectionTest")
text = tk.Text(root, width=96, height=8, font=("Georgia", 14))
text.insert("1.0", sample)
text.pack(padx=16, pady=16)
root.update_idletasks()
root.geometry("900x240+120+120")
text.focus_set()
root.attributes("-topmost", True)
root.after(300, lambda: (root.focus_force(), text.focus_set(), text.tag_add("sel", "1.0", "end")))
root.mainloop()
