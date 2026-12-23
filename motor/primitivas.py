class AccionTick:
    def __init__(self):
        self.accion=None
    def registrar(self,typo,x,y,z):
        #solo se puede asignar una vez
        if self.accion is None:
            self.accion=(typo,x,y,z)

#solo escriben la clase AccionTick
def correr(primitiva_ex:AccionTick, x:int, y:int, z:int):
    primitiva_ex.registrar("correr",x,y,z)

def patear(primitiva_ex:AccionTick, x:int, y:int, z:int):
    primitiva_ex.registrar("patear",x,y,z)
#los diccionarios de python guardan funciones que se pueden ejecutar


primitivas = {
    "correr": correr,
    "patearConFuerza": patear
}
