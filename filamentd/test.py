import os
import sys
import logging

import remi.gui as gui  # pyright: ignore
from remi import App, start  # pyright: ignore



class Ball(gui.Widget, gui.EventSource):
    def __init__(self, *args, **kwargs):
        super(Ball, self).__init__(**kwargs)
        #gui.EventSource.__init__(self, *args, **kwargs)
#        super(gui.Widget, self).__init__(*args, **kwargs)         # Init with original Image size
#        super(gui.EventSource, self).__init__(*args, **kwargs)         # Init with original Image size
        self.style['background-repeat'] = "no-repeat"               # No tiling of BG
        self.style['background-size'] = "cover"                     # Fit Image to Widget size
        self.style['background-position'] = "center center"         # Center Image in Widget
        self.style['border'] = '1px solid black'                    # Draw a border (for debugging)
        #self.attributes['id'] = "fooo"
        self.color = "#00ff00"
        self.type = 'p'
        #self.add_class('Widget')
        # This is needed in conjunction with the children stuff in setColor(...) for UI updates to happen.
        self.add_child('text', self.color)
        self.onclick.do(self.handleclick)

    def innerHTML(self, local_changed_widgets):
        return f"<span style = 'background-color:{self.color}; width:20px; height:20px; border-radius: 50%; display: inline-block;'></span>{self.color}"

    #def repr(self, changed_widgets=None) -> str:
    #    logging.info("Updating circle")
    #    self._set_updated()
    #    return f"<span style = 'background-color:{self.color}; width:20px; height:20px; border-radius: 50%; display: inline-block;'></span>{self.color}"

    def setColor(self, color: str):
        logging.info(f"Circle got new color {color}")
        self.children['text'] = self.color
        self.color = color
        self.redraw()

    def handleclick(self, emittingWidget):
        logging.info("Clicked")


class TestApp(App):
    def __init__(self, *args):
        super(TestApp, self).__init__(*args)

    def main(self):
        container = gui.VBox(width=300, height=200)
        default_style = {"box-shadow": "none", "border-style": "solid", "border-radius": "10px"}

        self.label = gui.Label("Foo")
        self.ball = Ball(width=100, height=100)
        #self.colorPicker1 = gui.ColorPicker('#ffbb00', width=30, height=30, margin='10px')
        #self.colorPicker1.onchange.do(self.color_picker_changed)
        #self.colorPicker1.set_enabled(False)
        self.colorPicker2 = gui.ColorPicker('#ff0000', width=30, height=30, margin='10px')
        self.colorPicker2.onchange.do(self.color_picker_changed)
        #self.colorPicker2.onblur.do(self.color_picker_changed)

        container.append(self.label)
        container.append(self.ball)
        #container.append(self.colorPicker1)
        container.append(self.colorPicker2)
        self.container = container
        return container

    def color_picker_changed(self, widget, value):
        logging.info('New color value: ' + value)
        self.label.set_text('New color value: ' + value)
        self.ball.setColor(value)

logging.basicConfig(
    format="{asctime} - {levelname} - {message}",
    style="{",
    datefmt="%Y-%m-%d %H:%M",
    level=logging.DEBUG,
)

logging.getLogger('remi.gui').setLevel(logging.DEBUG)

address = "0.0.0.0" if "-g" in sys.argv else "127.0.0.1"
debug = "-v" in sys.argv
start_browser = "-b" in sys.argv
start(TestApp, address=address, port=8888, start_browser=start_browser, debug=debug)
