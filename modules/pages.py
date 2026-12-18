from collections.abc import Callable
from typing import Any

import pymupdf
from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QListView, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout,
)


class GridList(QListWidget):
    # Qt's icon mode moves the painted icons without updating the underlying row order.
    def reorder(self, insertion):
        rows=sorted(self.row(x) for x in self.selectedItems())
        if not rows:return
        insertion-=sum(i<insertion for i in rows)
        moving=[self.takeItem(i) for i in reversed(rows)]
        self.clearSelection()
        for item in moving:
            self.insertItem(insertion,item)
            item.setSelected(True)
        self.doItemsLayout()

    def dropEvent(self,event):
        if event.source() is not self:
            event.ignore()
            return
        at=event.position().toPoint()
        item=self.itemAt(at)
        insertion=self.count() if item is None else self.row(item)+int(at.x()>self.visualItemRect(item).center().x())
        self.reorder(insertion)
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

class SortPages(QDialog):
    def __init__(self, doc: pymupdf.Document, parent=None) -> None:
        super().__init__(parent)
        self._doc = doc
        self._thumb_size = QSize(140, 190)
        self._rendered: set[int] = set()
        self.setWindowTitle("页面排序")
        self.resize(760, 540)

        lw = self.list_widget = GridList(self)
        lw.setViewMode(QListView.ViewMode.IconMode)
        lw.setMovement(QListView.Movement.Snap)
        lw.setResizeMode(QListView.ResizeMode.Adjust)
        lw.setUniformItemSizes(True)
        lw.setIconSize(self._thumb_size)
        lw.setGridSize(QSize(164, 224))
        lw.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        lw.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        lw.setDefaultDropAction(Qt.DropAction.MoveAction)
        lw.setDropIndicatorShown(True)

        placeholder = QPixmap(self._thumb_size)
        placeholder.fill(QColor(235, 235, 235))
        icon = QIcon(placeholder)
        for idx in range(len(self._doc)):
            item = QListWidgetItem(icon, f"第 {idx + 1} 页")
            item.setData(Qt.ItemDataRole.UserRole, idx)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
            lw.addItem(item)

        self.delete_btn = QPushButton("删除选中页", self)
        self.cancel_btn = QPushButton("取消", self)
        self.ok_btn = QPushButton("确定", self)
        self.ok_btn.setDefault(True)
        btn_row = QHBoxLayout()
        for widget in (self.delete_btn, None, self.cancel_btn, self.ok_btn):
            btn_row.addWidget(widget) if widget else btn_row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(lw)
        layout.addLayout(btn_row)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._render_visible)
        self.delete_btn.clicked.connect(self._delete_selected)
        self.ok_btn.clicked.connect(self.accept)
        self.cancel_btn.clicked.connect(self.reject)
        lw.itemSelectionChanged.connect(self._update_buttons)
        lw.verticalScrollBar().valueChanged.connect(self._schedule_render)
        lw.horizontalScrollBar().valueChanged.connect(self._schedule_render)
        lw.model().rowsInserted.connect(self._schedule_render)
        lw.model().rowsMoved.connect(self._schedule_render)
        self._update_buttons()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._schedule_render()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._schedule_render()

    def _schedule_render(self, *_args) -> None:
        self._timer.start(30)

    def _render_icon(self, page_idx: int) -> QIcon:
        page = self._doc.load_page(page_idx)
        rect, dpr = page.rect, max(1.0, self.devicePixelRatioF())
        scale = min(self._thumb_size.width() / max(rect.width, 1.0), self._thumb_size.height() / max(rect.height, 1.0)) * dpr
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
        pixmap = QPixmap.fromImage(QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy())
        pixmap.setDevicePixelRatio(dpr)
        return QIcon(pixmap)

    def _render_visible(self) -> None:
        if (vp := self.list_widget.viewport().rect()).isEmpty():
            return
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            page_idx = int(item.data(Qt.ItemDataRole.UserRole))
            if page_idx not in self._rendered and vp.intersects(self.list_widget.visualItemRect(item)):
                item.setIcon(self._render_icon(page_idx))
                self._rendered.add(page_idx)

    def _update_buttons(self) -> None:
        self.delete_btn.setEnabled(bool(self.list_widget.selectedItems()) and self.list_widget.count() > 1)

    def _delete_selected(self) -> None:
        selected = self.list_widget.selectedItems()
        if not selected:
            return
        if len(selected) >= self.list_widget.count():
            QMessageBox.warning(self, "提示", "至少保留一页。")
            return
        for item in selected:
            self.list_widget.takeItem(self.list_widget.row(item))
        self._update_buttons()
        self._schedule_render()

    def order(self) -> list[int]:
        return [int(self.list_widget.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.list_widget.count())]
