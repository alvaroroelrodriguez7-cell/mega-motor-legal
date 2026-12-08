"""El equipo virtual de la oficina."""
from .animacion import Animacion
from .guionista import Guionista
from .miniaturas import Miniaturas
from .retencion import Retencion
from .studio import Studio
from .tendencias import Tendencias
from .voz import Voz

EQUIPO = [Tendencias, Guionista, Voz, Animacion, Miniaturas, Studio, Retencion]
