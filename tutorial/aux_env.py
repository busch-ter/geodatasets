# aux_env.py — V10
import geo_notebook as gn
from IPython.display import display
from ipyleaflet import (
    Map,
    Marker,
    MarkerCluster,
    Polyline,
    AwesomeIcon
)

import json
import numpy as np
from pathlib import Path

from ipywidgets import Output
import ipywidgets as widgets
from IPython.display import clear_output

# =========================================================
# CAMADA BHNS
# =========================================================

class BhnsLayer:

    def __init__(
        self,
        map_widget,
        on_point_selected=None,
        debug_output=None,
        max_markers=500,
        bounds_margin=0.2,
    ):

        self.map = map_widget

        self.cluster = None

        self.features = []

        self.by_name = {}

        # V6: callback chamado ao clicar num equipamento BHNS,
        # alimentando a mesma análise de TX/RX usada pelos cliques
        # em qualquer outro ponto do mapa (ver create_map/register_point).
        self.on_point_selected = on_point_selected

        # V7: onde imprimir logs (o mesmo Output já exibido no
        # notebook via display(debug)). Se None, usa print() normal.
        self.debug_output = debug_output

        # V7: número máximo de marcadores criados de uma vez, como
        # proteção contra áreas muito densas de rádios.
        self.max_markers = max_markers

        # V7: margem extra (fração do tamanho do viewport) somada
        # ao redor da área visível, para reduzir o "piscar" de
        # marcadores surgindo/sumindo bem na borda do mapa a cada
        # pequeno pan.
        self.bounds_margin = bounds_margin

        # V9: ícone compartilhado (um único objeto reaproveitado em
        # todos os marcadores desta camada) para diferenciar
        # visualmente dos postes.
        self._icon = AwesomeIcon(
            name="wifi",
            marker_color="blue",
            icon_color="white",
        )

        # V7: cache de marcadores já criados (reaproveitados quando
        # o rádio volta a ficar visível, em vez de recriar o widget).
        self._marker_cache = {}

    def _log(self, msg):

        if self.debug_output is not None:

            with self.debug_output:
                print(msg)

        else:

            print(msg)

    def _format_tooltip(self, props):
        """
        Monta o texto do tooltip (atributo 'title' do marcador,
        exibido nativamente pelo navegador ao passar o mouse) com
        todas as properties do GeoJSON. Genérico: não depende de
        um schema fixo de campos.

        Substitui o antigo popup-por-clique. Um tooltip via
        hover não compete com os cliques usados para definir TX/RX
        no mapa, então elimina de vez o conflito entre as duas
        interações.
        """

        if not props:
            return "Sem informações disponíveis"

        lines = []

        for key, value in props.items():

            label = str(key).replace("_", " ").capitalize()

            lines.append(f"{label}: {value}")

        return "\n".join(lines)

    def _make_marker(self, feature):
        """
        Cria (ou reaproveita, se já existir no cache) o Marker
        correspondente a uma feature.
        """

        key = id(feature)

        cached = self._marker_cache.get(key)

        if cached is not None:
            return cached

        props = feature["properties"]

        coords = feature["geometry"]["coordinates"]

        lon = coords[0]
        lat = coords[1]

        marker = Marker(

            location=(lat, lon),

            title=self._format_tooltip(props),

            icon=self._icon,

        )

        if self.on_point_selected is not None:

            marker.on_click(
                lambda latlng=(lat, lon), **kwargs: self.on_point_selected(latlng)
            )

        self._marker_cache[key] = marker

        return marker

    def _expand_bounds(self, bounds):

        (south, west), (north, east) = bounds

        lat_margin = (north - south) * self.bounds_margin
        lon_margin = (east - west) * self.bounds_margin

        return (
            (south - lat_margin, west - lon_margin),
            (north + lat_margin, east + lon_margin),
        )

    def _features_in_bounds(self, bounds):

        (south, west), (north, east) = bounds

        visible = []

        for feature in self.features:

            lon, lat = feature["geometry"]["coordinates"]

            if south <= lat <= north and west <= lon <= east:
                visible.append(feature)

        return visible

    def _update_visible_markers(self, change=None):
        """
        Recalcula quais rádios devem estar visíveis com base no
        viewport atual do mapa (m.bounds) e atualiza o cluster.
        Chamada automaticamente a cada pan/zoom.
        """

        bounds = self.map.bounds

        if not bounds:
            return

        expanded = self._expand_bounds(bounds)

        visible_features = self._features_in_bounds(expanded)

        total_visible = len(visible_features)

        truncated = total_visible > self.max_markers

        if truncated:
            visible_features = visible_features[: self.max_markers]

        markers = [self._make_marker(f) for f in visible_features]

        if self.cluster is None:

            self.cluster = MarkerCluster(
                markers=markers,
                name="BHNS",
            )

            self.map.add_layer(self.cluster)

        else:

            self.cluster.markers = tuple(markers)

        if truncated:
            self._log(
                f"[BHNS] {total_visible} rádios na área — mostrando "
                f"os primeiros {self.max_markers} (dê zoom para "
                f"reduzir a área e ver os demais)."
            )
        else:
            self._log(f"[BHNS] {total_visible} rádios visíveis na área atual.")

    def load(self, bhns_file):

        if bhns_file is None:
            return

        bhns_path = Path(bhns_file)

        if not bhns_path.exists():
            return

        with bhns_path.open(
            "r",
            encoding="utf-8"
        ) as f:

            data = json.load(f)

        self.features = data.get("features", [])

        self.by_name = {
            feature["properties"].get("name", ""): feature
            for feature in self.features
        }

        print(
            f"[BHNS] {len(self.features)} rádios no arquivo "
            f"(carregamento sob demanda pela área visível do mapa)."
        )

        # V7: recalcula os marcadores visíveis a cada pan/zoom
        self.map.observe(self._update_visible_markers, names="bounds")

        # Se o mapa já tiver bounds conhecidos (ex.: reload de
        # célula com o widget já renderizado antes), atualiza já
        if self.map.bounds:
            self._update_visible_markers()


# =========================================================
# CAMADA DE POSTES (poles_geo.json)
# =========================================================

class PoleLayer:
    """
    Camada de postes da concessionária, carregada sob demanda pela
    área visível do mapa — mesmo princípio da BhnsLayer, mas com
    filtragem por viewport feita com numpy (arrays de lat/lon) em
    vez de loop Python puro, pois o volume de postes é ordens de
    grandeza maior que o de rádios BHNS (centenas de milhares de
    pontos, contra alguns milhares). Um loop Python simples ainda
    funcionaria, mas fica sensivelmente mais lento a cada pan/zoom
    nessa escala; numpy resolve isso com folga.

    Classe independente da BhnsLayer (não compartilha uma base
    comum) por opção — mais simples de ler isoladamente, ao custo
    de alguma duplicação de código entre as duas.
    """

    def __init__(
        self,
        map_widget,
        on_point_selected=None,
        debug_output=None,
        max_markers=None,
        bounds_margin=0.2,
        min_zoom=13,
    ):

        self.map = map_widget

        self.cluster = None

        self.features = []

        self.by_name = {}

        # Clique num poste também define TX/RX (mesma análise de
        # link usada pelo clique no mapa e nos rádios BHNS).
        self.on_point_selected = on_point_selected

        self.debug_output = debug_output

        # None = sem limite (mostra todos os postes visíveis no
        # viewport). Como proteção principal contra volume excessivo
        # em zoom aberto, ver `min_zoom` abaixo — o max_markers aqui
        # é só uma rede de segurança extra, se necessário.
        self.max_markers = max_markers

        self.bounds_margin = bounds_margin

        # Abaixo deste zoom, não tenta renderizar postes
        # individualmente: em zoom muito aberto (ex.: estado
        # inteiro), mostrar só "os primeiros N" do arquivo não é
        # uma amostra representativa da distribuição real — dá a
        # falsa impressão de que os postes estão concentrados numa
        # única região. Melhor não mostrar nada e pedir zoom.
        self.min_zoom = min_zoom

        # V9: ícone compartilhado (raio/laranja), diferente do
        # ícone dos rádios BHNS (wifi/azul), para diferenciação
        # visual das duas camadas no mapa.
        self._icon = AwesomeIcon(
            name="bolt",
            marker_color="orange",
            icon_color="white",
        )

        self._marker_cache = {}

        # Arrays numpy paralelos a self.features (mesmo índice),
        # usados para a filtragem vetorizada por bounds.
        self._lons = np.array([])
        self._lats = np.array([])

    def _log(self, msg):

        if self.debug_output is not None:

            with self.debug_output:
                print(msg)

        else:

            print(msg)

    def _format_tooltip(self, props):
        """
        Mesma lógica genérica da BhnsLayer: exibe todas as
        properties do GeoJSON como texto multi-linha no tooltip
        nativo (hover), sem depender de um schema fixo.
        """

        if not props:
            return "Sem informações disponíveis"

        lines = []

        for key, value in props.items():

            label = str(key).replace("_", " ").capitalize()

            lines.append(f"{label}: {value}")

        return "\n".join(lines)

    def _make_marker(self, feature):

        key = id(feature)

        cached = self._marker_cache.get(key)

        if cached is not None:
            return cached

        props = feature["properties"]

        coords = feature["geometry"]["coordinates"]

        lon = coords[0]
        lat = coords[1]

        marker = Marker(

            location=(lat, lon),

            title=self._format_tooltip(props),

            icon=self._icon,

        )

        if self.on_point_selected is not None:

            marker.on_click(
                lambda latlng=(lat, lon), **kwargs: self.on_point_selected(latlng)
            )

        self._marker_cache[key] = marker

        return marker

    def _expand_bounds(self, bounds):

        (south, west), (north, east) = bounds

        lat_margin = (north - south) * self.bounds_margin
        lon_margin = (east - west) * self.bounds_margin

        return (
            (south - lat_margin, west - lon_margin),
            (north + lat_margin, east + lon_margin),
        )

    def _features_in_bounds(self, bounds):
        """
        Filtragem vetorizada com numpy — ordens de magnitude mais
        rápida que um loop Python puro na escala de centenas de
        milhares de postes (medido: ~1-2ms vs ~50-80ms).
        """

        (south, west), (north, east) = bounds

        if self._lats.size == 0:
            return []

        mask = (
            (self._lats >= south) & (self._lats <= north) &
            (self._lons >= west) & (self._lons <= east)
        )

        idx = np.nonzero(mask)[0]

        return [self.features[i] for i in idx]

    def _update_visible_markers(self, change=None):

        bounds = self.map.bounds

        if not bounds:
            return

        current_zoom = self.map.zoom

        if self.min_zoom is not None and current_zoom < self.min_zoom:

            if self.cluster is not None:
                self.cluster.markers = tuple()

            self._log(
                f"[POLES] Dê zoom para ver os postes "
                f"(zoom atual: {current_zoom}, mínimo: {self.min_zoom})."
            )

            return

        expanded = self._expand_bounds(bounds)

        visible_features = self._features_in_bounds(expanded)

        total_visible = len(visible_features)

        truncated = (
            self.max_markers is not None
            and total_visible > self.max_markers
        )

        if truncated:
            visible_features = visible_features[: self.max_markers]

        markers = [self._make_marker(f) for f in visible_features]

        if self.cluster is None:

            self.cluster = MarkerCluster(
                markers=markers,
                name="POLES",
            )

            self.map.add_layer(self.cluster)

        else:

            self.cluster.markers = tuple(markers)

        if truncated:
            self._log(
                f"[POLES] {total_visible} postes na área — mostrando "
                f"os primeiros {self.max_markers} (dê zoom para "
                f"reduzir a área e ver os demais)."
            )
        else:
            self._log(f"[POLES] {total_visible} postes visíveis na área atual.")

    def load(self, poles_file):

        if poles_file is None:
            return

        poles_path = Path(poles_file)

        if not poles_path.exists():
            return

        with poles_path.open(
            "r",
            encoding="utf-8"
        ) as f:

            data = json.load(f)

        self.features = data.get("features", [])

        if self.features:

            coords = np.array([
                f["geometry"]["coordinates"] for f in self.features
            ])

            self._lons = coords[:, 0]
            self._lats = coords[:, 1]

        else:

            self._lons = np.array([])
            self._lats = np.array([])

        self.by_name = {
            feature["properties"].get("name", ""): feature
            for feature in self.features
        }

        print(
            f"[POLES] {len(self.features)} postes no arquivo "
            f"(carregamento sob demanda pela área visível do mapa)."
        )

        self.map.observe(self._update_visible_markers, names="bounds")

        if self.map.bounds:
            self._update_visible_markers()


def create_map(geo, center=None, zoom=12):

    if center is None:
        center = getattr(
            geo,
            "map_center",
            (-25.43, -49.27)
        )

    geo.map_center = center

    m = Map(
        center=center,
        zoom=zoom
    )

    out = Output()

    tx = None
    rx = None
    line = None

    def register_point(latlng):
        """
        Registra um ponto (TX ou RX) para a análise de enlace.

        Usada tanto pelo clique em qualquer lugar do mapa quanto
        pelo clique num equipamento BHNS (ver BhnsLayer), para que
        as duas formas de seleção alimentem a mesma análise.
        """

        nonlocal tx, rx, line

        with out:

            if tx is None:

                tx = tuple(latlng)

                m.add_layer(
                    Marker(location=tx)
                )

                print(f"[LINK] TX definido em {tx}")

                return

            if rx is None:

                rx = tuple(latlng)

                m.add_layer(
                    Marker(location=rx)
                )

                line = Polyline(
                    locations=[tx, rx],
                    weight=3
                )

                m.add_layer(line)

                print(f"[LINK] RX definido em {rx}")

                print("[LINK] Chamando geo.link(tx, rx)...")

                try:

                    geo.link(tx, rx)

                    print("[LINK] geo.link() concluído com sucesso.")

                except Exception as e:

                    print(f"[LINK] ERRO em geo.link(): {e}")

                return

            # TX e RX já definidos: um novo clique inicia um novo
            # par, permitindo encadear várias análises sem precisar
            # reiniciar o kernel.
            if line is not None:
                m.remove_layer(line)
                line = None

            tx = tuple(latlng)
            rx = None

            m.add_layer(
                Marker(location=tx)
            )

            print(f"[LINK] Novo par iniciado. TX definido em {tx}")

    def handle_click(**kwargs):

        if kwargs.get("type") != "click":
            return

        register_point(kwargs["coordinates"])

    m.on_interaction(handle_click)

    # V6: exposto para que outras camadas (ex.: BhnsLayer) também
    # possam alimentar a mesma análise de TX/RX.
    m.register_point = register_point

    return m, out
    
def init_geo(base_url):
    return gn.GeoNotebook(base_url=base_url)


def init_map(
    geo,
    center=None,
    zoom=12,
    bhns_file="bhns_geo.json",
    max_markers=500,
    bounds_margin=0.2,
    poles_file="poles_geo.json",
    pole_max_markers=2000,
    pole_bounds_margin=0.2,
    pole_min_zoom=13,
):

    geo.map_center = center

    m, out = create_map(
        geo,
        center=center,
        zoom=zoom
    )

    bhns = BhnsLayer(
        m,
        on_point_selected=m.register_point,
        debug_output=out,
        max_markers=max_markers,
        bounds_margin=bounds_margin,
    )

    bhns.load(bhns_file)

    m.bhns = bhns

    poles = PoleLayer(
        m,
        on_point_selected=m.register_point,
        debug_output=out,
        max_markers=pole_max_markers,
        bounds_margin=pole_bounds_margin,
        min_zoom=pole_min_zoom,
    )

    poles.load(poles_file)

    m.poles = poles

    return m, out


# =========================================================
# CAPITAIS (para o DropDown)
# =========================================================

capital_items = [

    "──────── NORTE ────────",
    "Belém",
    "Boa Vista",
    "Macapá",
    "Manaus",
    "Palmas",
    "Porto Velho",
    "Rio Branco",

    "──────── NORDESTE ────────",
    "Aracaju",
    "Fortaleza",
    "João Pessoa",
    "Maceió",
    "Natal",
    "Recife",
    "Salvador",
    "São Luís",
    "Teresina",

    "──────── CENTRO-OESTE ────────",
    "Brasília",
    "Campo Grande",
    "Cuiabá",
    "Goiânia",

    "──────── SUDESTE ────────",
    "Belo Horizonte",
    "Rio de Janeiro",
    "São Paulo",
    "Vitória",

    "──────── SUL ────────",
    "Curitiba",
    "Florianópolis",
    "Porto Alegre",
]


# =========================================================
# COORDENADAS DAS CAPITAIS
# =========================================================

capitals = {

    # ======================================================
    # NORTE
    # ======================================================
    "Belém": (-1.4558, -48.4902),
    "Boa Vista": (2.8235, -60.6753),
    "Macapá": (0.0349, -51.0694),
    "Manaus": (-3.1190, -60.0217),
    "Palmas": (-10.1840, -48.3336),
    "Porto Velho": (-8.7608, -63.8999),
    "Rio Branco": (-9.9747, -67.8243),

    # ======================================================
    # NORDESTE
    # ======================================================
    "Aracaju": (-10.9472, -37.0731),
    "Fortaleza": (-3.7319, -38.5267),
    "João Pessoa": (-7.1150, -34.8641),
    "Maceió": (-9.6658, -35.7353),
    "Natal": (-5.7945, -35.2110),
    "Recife": (-8.0476, -34.8770),
    "Salvador": (-12.9718, -38.5011),
    "São Luís": (-2.5307, -44.3068),
    "Teresina": (-5.0892, -42.8019),

    # ======================================================
    # CENTRO-OESTE
    # ======================================================
    "Brasília": (-15.793889, -47.882778),
    "Campo Grande": (-20.4697, -54.6201),
    "Cuiabá": (-15.6014, -56.0979),
    "Goiânia": (-16.6869, -49.2648),

    # ======================================================
    # SUDESTE
    # ======================================================
    "Belo Horizonte": (-19.9167, -43.9345),
    "Rio de Janeiro": (-22.9108, -43.1768),
    "São Paulo": (-23.5503, -46.6340),
    "Vitória": (-20.3155, -40.3128),

    # ======================================================
    # SUL
    # ======================================================
    "Curitiba": (-25.4300, -49.2700),
    "Florianópolis": (-27.5900, -48.5500),
    "Porto Alegre": (-30.0346, -51.2177),
}
