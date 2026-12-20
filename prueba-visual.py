#!/usr/bin/python
"""Ventana de prueba; solo anota booleanos, nunca escribe el contenido del campo."""
import json, os
from pathlib import Path
from PyQt6.QtWidgets import QApplication,QWidget,QLineEdit,QLabel,QVBoxLayout
from PyQt6.QtCore import QEvent
class Field(QLineEdit):
    def __init__(self):
        super().__init__();self.checked=False;self.clicked=False
        self.setPlaceholderText("Campo vacío para comprobar la escritura de la IA")
        self.textChanged.connect(self.validate)
    def validate(self,t):
        self.checked=t=="prueba mcp 314"
        self.report()
    def mousePressEvent(self,event):
        self.clicked=True; self.report();super().mousePressEvent(event)
    def report(self):
        p=Path(os.environ["XDG_RUNTIME_DIR"])/"mcp-control-prueba-visual.json"
        tmp=p.with_suffix(".tmp")
        with tmp.open("w") as f:json.dump({"texto_de_prueba_recibido":self.checked,"campo_pulsado":self.clicked},f)
        tmp.replace(p)
        badge.setText("Texto de la IA recibido" if self.checked else "Sin texto de prueba todavía")
app=QApplication([])
w=QWidget();w.setWindowTitle("Prueba MCP · Campo vacío");w.resize(470,140)
l=QVBoxLayout(w);l.addWidget(QLabel("Para probar el teclado, haz clic en el campo y avísame."));f=Field();l.addWidget(f);badge=QLabel();l.addWidget(badge);f.report();w.show()
app.exec()
