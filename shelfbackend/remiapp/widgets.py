from typing import Any
from remi.gui import *

class Circle(Widget):
    """A CSS based filled circle."""

    def __init__(self, radius: int = 15, color: str = "#000", thickness: int = 3, *args: dict[Any, Any], **kwargs: dict[Any, Any]):
        """Initialize the spinner

        Args:
            radius (int, optional): Radius of circle. Defaults to 15.
            color (str, optional): Color of circle. Defaults to "#000".
            kwargs: See Widget.__init__()
        """
        self.radius = radius
        self.color = color
        style = {
            #"width": f"{2*size}px",
            #"height": f"{2*size}px",
            # Feeble attempt to center the spinner vertically when it appears next to a button
            #"margin": "10px 10px -5px 10px",
            #"border": f"{thickness}px solid {color}",
            #"border-bottom-color": "transparent",
            #"border-radius": "50%",
            #"display": "inline-block",
            #"box-sizing": "border-box",
            #"animation": "rotation 1s linear infinite",
            #"visibility": "hidden", # Spinner is hidden when created
        }

        super(Circle, self).__init__(style = style, *args, **kwargs) # type: ignore
        self.attributes["class"] = "div"

    def set_color(self, color: str):
        self.color = color
        #self.style["color"] = color

    def innerHTML(self, local_changed_widgets: Any):
        del local_changed_widgets
        return f"<svg height=\"{2*self.radius}\" width=\"{2*self.radius}\" xmlns=\"http://www.w3.org/2000/svg\">\n<circle r=\"{self.radius}\" cx=\"{self.radius}\" cy=\"{self.radius}\" fill=\"{self.color}\"/>\n</svg>"

class IconButton(Widget):
    """A button that consists of a FontAwesome icon, the pen icon by default.
    Currently depends on the css in main() below.
    Has to be used in conjunction with its event onclick.
    Use Widget.onclick.connect in order to register the listener.
    """
    def __init__(self, slot_index: int, *args: dict[Any, Any], icon: str = "fa-edit", **kwargs: dict[Any, Any]):
        """
        Args:
            icon: FontAwesome 4 icon class, eg. "fa-eraser"
            kwargs: See Widget.__init__()
        """
        style: Any = {**kwargs.pop("style", {}), "box-shadow": "none", "border-style": "none",
            "background-color": "white",
            "color": "black",
            #"width": "16",
            #"height": "16"
        }
        kwargs["style"] = style
        super(IconButton, self).__init__(*args, **kwargs) # type: ignore
        self.type = "button"
        self.visible = True
        self.slot_index = slot_index
        self.icon = icon

    def innerHTML(self, local_changed_widgets: Any):
        del local_changed_widgets
        return f"<i class=\"fa {self.icon}\"></i>" if self.visible else ""

    def hide(self):
        self.visible = False
        # This causes a redraw of the button
        self.style.onchange()

    def show(self):
        self.visible = True
        # This causes a redraw of the button
        self.style.onchange()
