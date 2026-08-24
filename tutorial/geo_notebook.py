import base64
from io import BytesIO
from dataclasses import dataclass

import requests
from PIL import Image
from IPython.display import display
from IPython.display import display, JSON, HTML

import inspect


@dataclass
class APIResult:
    kind: str
    data: object
    response: requests.Response | None = None

    def _repr_pretty_(self, p, cycle):
        if cycle:
            p.text("APIResult(...)")
        else:
            p.text(f"APIResult(kind={self.kind!r})")

    def __repr__(self):
        return f"APIResult(kind={self.kind!r})"


class GeoNotebook:

    def __init__(
        self,
        base_url="http://10.32.13.61:8080",
        ollama_url="http://172.17.0.3:11434",
        timeout=20
    ):
        self.base_url = base_url.rstrip("/")
        self.ollama_url = ollama_url.rstrip("/")
        self.timeout = timeout
        self.user_id = None
        self.token = None

#------------------------------------
    def call_api(
        self,
        route,
        params=None,
        body=None,
        method="get",
        timeout=None,
        display_result=True,        
    ):
        if self.user_id:
            url = f"{self.base_url}/{self.user_id}/{route.lstrip('/')}"
            headers = {"X-Token": self.token }
        else:
            url = f"{self.base_url}/{route.lstrip('/')}"
            headers = {}            

        timeout = timeout or self.timeout
        method = method.lower()

        try:
            if method == "post":
                response = requests.post(url, params=params, headers=headers, json=body, timeout=timeout)
            else:
                response = requests.get(url, params=params, headers=headers, timeout=timeout)

            response.raise_for_status()
            result = self._parse_response(response)

        except requests.HTTPError as e:
            response = getattr(e, "response", None)
            result = APIResult(
                "http_error",
                {"status": "error", "kind": "http_error", "data": str(e)},
                response,
            )
        except requests.RequestException as e:
            result = APIResult(
                "request_error",
                {"status": "error", "kind": "request_error", "data": str(e)},
                None,
            )
        except Exception as e:
            result = APIResult(
                "error",
                {"status": "error", "kind": "client_error", "data": str(e)},
                None,
            )

        if display_result:
            self._display_result(result)
            return None
        return result

    def _parse_response(self, response):
        ctype = (response.headers.get("content-type") or "").lower()

        if "application/json" in ctype:
            return self._parse_json_payload(response.json(), response)

        if ctype.startswith("image/"):
            img = Image.open(BytesIO(response.content))
            return APIResult("image", img, response)

        if "text/" in ctype:
            return APIResult("text", response.text, response)

        return APIResult("bytes", response.content, response)

    def _parse_json_payload(self, data, response):
        if not isinstance(data, dict):
            return APIResult("json", data, response)

        status = str(data.get("status", "")).lower()
        kind = data.get("kind")
        payload = data.get("data")

        if kind == "image" and status == "ok":
            img = Image.open(BytesIO(base64.b64decode(payload)))
            return APIResult("image", img, response)

        if kind == "text":
            return APIResult("text", {"status": status, "data": payload}, response)

        return APIResult("json", data, response)

    def _display_result(self, result):
        if result.kind == "image":
            display(result.data)
            return

        if result.kind == "text":
            status = result.data.get("status", "")
            txt = result.data.get("data")

            if txt:
                if status == "ok":
                    display(HTML(f"✅ {txt}"))
                else:
                    display(HTML(f"❌ {txt}"))
            return

        if result.kind == "json":
            data = result.data

            if not isinstance(data, dict):
                display(JSON(data))
                return

            status = str(data.get("status", "")).lower()
            kind = data.get("kind")
            payload = data.get("data")

            if status == "error":
                if kind == "http_error":
                    display(f"❌ HTTP/backend error: {payload}")
                elif kind == "request_error":
                    display(f"❌ Request error: {payload}")
                elif kind == "client_error":
                    display(f"❌ Client error: {payload}")
                else:
                    display(f"❌ Error: {payload}")
                return

            if "data" not in data:
                display(JSON(data))
                return

            if payload is None:
                return

            if isinstance(payload, (dict, list)):
                display(JSON(payload))
            else:
                display(payload)
            return

        if result.kind == "http_error":
            display(f"❌ HTTP/backend error: {result.data.get('data', 'Unknown error')}")
            return

        if result.kind == "request_error":
            display(f"❌ Request error: {result.data.get('data', 'Unknown error')}")
            return

        if result.kind == "error":
            display(f"❌ Client error: {result.data.get('data', 'Unknown error')}")
            return
     
    def doc(self, name):
        method = getattr(self, name)
        print(f'\n*** {name} ***')
        print(inspect.cleandoc(method.__doc__))

#---------------------------------------
    def register(self, user_id):
        res = self.call_api("register", params={"user_id": user_id}, method="post", display_result=False)
        self.user_id = res.data['user_id']
        self.token = res.data['token']
        display(HTML(f"✅ {res.data['status']}"))


    def link(self, tx, rx, prepare_link=True, **kwargs):
        """
        Updates the active link stored in the backend runtime..

        Mandatory params
        ----------
        tx : (lat, lon) 
        rx : (lat, lon)

        Optional (must include param name)
        ----------
        tx_ha: tx antenna height in meters (default = 7)
        rx_ha: rx antenna height in meters (default = 7)
        freq_mhz: frequency of the RF signal in mHz (default = 900)
        tx_ha_abs: tx absolute antenna height (including DTM) in meters
        rx_ha_abs: tx absolute antenna height (including DTM) in meters
        on_rooftop: add building height automatically (True or False)    

        Return:
        ---------
        JSON response from the backend. Access payload with `result.data`.
        """
        tx_lat, tx_lon = tx
        rx_lat, rx_lon = rx

        params = {
            "tx_lat": tx_lat,
            "tx_lon": tx_lon,
            "rx_lat": rx_lat,
            "rx_lon": rx_lon,
            **kwargs,
        }
        
        if prepare_link:
            self.call_api("set_link", params=params, method="post", display_result=False)    
            return self.call_api("prepare_profiles", method="post")
        else:
            self.call_api("set_link", params=params, method="post", display_result=True)
          
    def link_area(self, ds_string : str):
        """
        Shows the visual representation of the DEM source for the link area

        Mandatory params
        ----------
        ds_string: COVER, DTM or DSM

        APIResult
        -------
        Visual representation of the link area
        """

        return self.call_api("link_area", params={"ds_string": ds_string}, method="get") 

    def link_profile(self, v_h=0, **kwargs):
        """
        Shows the elevation profile of a slice of the horizontal fresnel plane.

        Mandatory params
        ----------
        v_h : horizontal fresnel offset where left > 0 (defaut = 0)

        Optional (must include param name)
        ----------
        figsize: figure size (w, h) in inches
        dpi: figure dpi (pixels per inch)
        
        Return:
        ---------
        Visual representation of the link profile.
        """
                
        return self.call_api(
            "link_profile", 
            params={"v_h": v_h},
            body={"options": kwargs} if kwargs is not None else None,
            method="post")

    def lulc_fresnel(self, **kwargs):        
        return self.call_api("lulc_fresnel", 
            body={"options": kwargs} if kwargs is not None else None,
            method="post")

    def dem_tiles(self, ds_string : str, **kwargs):
        params = {"ds_string": ds_string}
        options = ['downscale', 'minio_time', 'direction', 'reverse']
        for o in options:
            if o in kwargs:
                params[o] = kwargs[o]

        return self.call_api("show_tiff_band", params=params, method="get")
   
    def dem_profiles(self, v_h=0, v_v=0, **kwargs):
        return self.call_api(
            "show_profiles",
            params={"v_h": v_h, "v_v": v_v},
            body={"options": kwargs} if kwargs is not None else None,
            method="post",
        )

    def dem_surface(self, ds, **kwargs):
        return self.call_api(
            "plot_surface_dict",
            params={"ds_string": ds},
            body={"options": kwargs} if kwargs is not None else None,
            method="post",
        )
       
    def bldg_prepare(self):
        """
        Load building information for the link - required for building clutering evaluation

        Return:
        ---------
        JSON response from the backend. Access payload with `result.data`.        
        """        
         
        return self.call_api('prepare_bldg', params={}, method="get", timeout=120 )
    
    def bldg_fresnel(self, **kwargs):   
        kwargs['base64'] = True     
        return self.call_api("bldg_fresnel", 
            body={"options": kwargs} if kwargs is not None else None,
            method="post")
    
    def bldg_profile(self, filtered=False, **kwargs):   
        kwargs['base64'] = True     
        return self.call_api("bldg_profile", 
            params = {"filtered": filtered}, 
            body={"options": kwargs} if kwargs is not None else None,
            method="post")
           
    def bldg_filter(self, v_v=-1, v_h=-1):
        params = {"v_v": v_v, "v_h" : v_h}        
        return self.call_api("bldg_filter", params=params, method="get")
    
    def bldg_invasions(self):        
        return self.call_api("bldg_invasions", params={}, method="get")

    def bldg_browser(self, order_by_invasion = False, **kwargs):   
        kwargs['base64'] = True        
        return self.call_api("bldg_browser", 
            body={"options": kwargs} if kwargs is not None else None,
            params={'order_by_invasion' : order_by_invasion}, 
            method="post")

    def bldg_next_invasion(self):        
        return self.call_api("bldg_next_invasion",         
            params={}, 
            method="get")
    
    def link_features(self):        
        return self.call_api("link_features",         
            params={}, 
            method="get")

    def get_link_features(self):
        return self.call_api(
            "link_features",
            method="get",
            display_result=False,
        )

    def ask_ollama(
        self,
        prompt: str,
        model="qwen3:8b",
        timeout=180,
        num_predict=120,
    ):
        """
        Sends a prompt to Ollama and returns the generated response.
        """
    
        response = requests.post(
            f"{self.ollama_url}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "think": False,
                "options": {
                    "temperature": 0.2,
                    "num_predict": num_predict,
                },
            },
            timeout=timeout,
        )
    
        response.raise_for_status()
    
        payload = response.json()
    
        return payload.get("response", "")
    
    def ask_ai(
        self,
        question: str,
        model="qwen3:8b",
        timeout=180,
        num_predict=180,
    ):
        """
        Analisa o enlace atual usando um LLM local via Ollama.
    
        O LLM atua como assistente técnico do planejamento de enlaces.
        Os dados físicos do enlace são obtidos exclusivamente através
        do endpoint /link_features.
        """
    
        # ---------------------------------------------------------
        # 1. Obtém as features calculadas pelo FastAPI
        # ---------------------------------------------------------
    
        result = self.get_link_features()
    
        if result is None:
            raise RuntimeError(
                "get_link_features() não retornou um resultado."
            )
    
        if result.kind != "json":
            raise RuntimeError(
                f"Resposta inesperada de link_features(): {result.kind}"
            )
    
        payload = result.data
    
        if not isinstance(payload, dict):
            raise RuntimeError(
                "Resposta de link_features() não é um dicionário."
            )
    
        if str(payload.get("status", "")).lower() != "ok":
            raise RuntimeError(
                f"Erro ao obter features do enlace: {payload}"
            )
    
        features = payload.get("data", {})
    
        if not isinstance(features, dict):
            raise RuntimeError(
                "Campo 'data' de link_features() não é um dicionário."
            )
    
        # ---------------------------------------------------------
        # 2. Contexto técnico do tutorial
        # ---------------------------------------------------------
    
        technical_context = f"""
    DADOS CALCULADOS PELO SISTEMA:
    
    Distância do enlace:
    {features.get("dist_m")} m
    
    Perda em espaço livre (FSPL):
    {features.get("fspl")} dB
    
    Perda por difração:
    {features.get("delta_diffra")} dB
    
    Invasão de terreno:
    {features.get("terrain")}
    
    Invasão de vegetação:
    {features.get("vegetation")}
    
    Invasão de edificações:
    {features.get("buildings")}
    
    Principais picos de terreno na análise de Fresnel:
    {features.get("terrain_peaks_vv")}
    
    Maior ângulo de obstrução observado:
    {features.get("max_obstruction_angle_rad")} rad
    
    Ângulo de elevação TX → RX:
    {features.get("tx_rx_elevation_angle_rad")} rad
    
    Folga da linha de visada próxima ao TX:
    {features.get("tx_near_terminal_clearance_m")} m
    
    Folga da linha de visada próxima ao RX:
    {features.get("rx_near_terminal_clearance_m")} m
    """.strip()
    
        # ---------------------------------------------------------
        # 3. Conhecimento básico para interpretação
        # ---------------------------------------------------------
    
        tutorial_context = """
    CONTEXTO DO PLANEJAMENTO DE ENLACES:
    
    O objetivo da análise é avaliar a propagação de um enlace
    de rádio entre um transmissor (TX) e um receptor (RX).
    
    Conceitos importantes:
    
    - LOS (Line of Sight): linha de visada direta entre TX e RX.
    - Zona de Fresnel: região ao redor da linha de visada que
      deve permanecer suficientemente livre de obstáculos.
    - Difração: ocorre quando obstáculos, especialmente o terreno,
      interferem na propagação e fazem a onda se espalhar ao redor
      deles.
    - Invasão de terreno: indica interferência do terreno na região
      analisada da zona de Fresnel.
    - Invasão de vegetação: indica interferência de vegetação na
      região da zona de Fresnel.
    - Invasão de edificações: indica interferência de prédios na
      região da zona de Fresnel.
    - FSPL: perda teórica de propagação em espaço livre.
    - delta_diffra: perda adicional calculada para a difração.
    - terrain_peaks_vv: principais obstruções de terreno expressas
      pelo parâmetro normalizado v_v.
    - max_obstruction_angle_rad: maior severidade geométrica de uma
      obstrução observada a partir de um dos terminais.
    - tx_near_terminal_clearance_m e rx_near_terminal_clearance_m:
      folgas da linha de visada em regiões próximas aos terminais.
    
    IMPORTANTE:
    Os valores acima foram calculados pelo sistema de planejamento.
    O modelo deve interpretá-los, mas não deve inventar medições,
    alturas, frequências, potências, ganhos de antena ou outros
    parâmetros que não estejam presentes nos dados.
    """.strip()
    
        # ---------------------------------------------------------
        # 4. Prompt
        # ---------------------------------------------------------
    
        prompt = f"""
    Você é o assistente técnico de um sistema de planejamento
    de enlaces de rádio chamado PlanApp.
    
    Seu papel é ajudar o usuário a compreender os resultados
    calculados pelo sistema.
    
    {tutorial_context}
    
    {technical_context}
    
    PERGUNTA DO USUÁRIO:
    {question}
    
    REGRAS:
    
    1. Responda em português.
    2. Use somente os dados fornecidos acima.
    3. Não invente valores.
    4. Não invente parâmetros que não foram fornecidos.
    5. Não substitua os cálculos do sistema por estimativas.
    6. Quando interpretar um indicador, explique brevemente seu
       significado físico.
    7. Se houver uma possível condição desfavorável, destaque-a.
    8. Diferencie claramente:
       - perda em espaço livre;
       - difração;
       - invasão de terreno;
       - vegetação;
       - edificações.
    9. Se os dados não forem suficientes para responder, diga
       explicitamente que não é possível concluir.
    10. Seja objetivo, mas didático, como em um tutorial de
        planejamento de enlaces.
    
    RESPOSTA:
    """.strip()
    
        # ---------------------------------------------------------
        # 5. Consulta o Ollama
        # ---------------------------------------------------------
    
        answer = self.ask_ollama(
            prompt=prompt,
            model=model,
            timeout=timeout,
            num_predict=num_predict,
        )
    
        print(answer)
    
        return answer

    def summarize_link(self):
        """
        Extrai apenas os principais indicadores do enlace.
        """
    
        result = self.get_link_features()
    
        payload = result.data
        features = payload.get("data", {})
    
        summary = {
            "dist_m": features.get("dist_m"),
            "fspl": features.get("fspl"),
            "delta_diffra": features.get("delta_diffra"),
            "terrain": features.get("terrain"),
            "vegetation": features.get("vegetation"),
            "buildings": features.get("buildings"),
        }
    
        return summary

    def ask_summary(
        self,
        model="qwen3:8b",
    ):
        """
        Gera um resumo executivo do enlace.
        """
    
        summary = self.summarize_link()
    
        prompt = f"""
    Você é um engenheiro de rádio.
    
    Produza um resumo técnico curto do enlace.
    
    Dados:
    
    {summary}
    
    Responda em no máximo 10 linhas.
    """
    
        answer = self.ask_ollama(
            prompt=prompt,
            model=model,
            timeout=120,
            num_predict=150,
        )
    
        print(answer)
    
        return answer

    def ask_risks(
        self,
        model="qwen3:8b",
    ):
        """
        Identifica riscos do enlace.
        """
    
        summary = self.summarize_link()
    
        prompt = f"""
    Você é especialista em planejamento RF.
    
    Analise os dados abaixo.
    
    {summary}
    
    Classifique o risco do enlace:
    
    BAIXO
    MÉDIO
    ALTO
    
    Explique os motivos.
    
    Considere principalmente:
    
    - difração
    - invasões de terreno
    - vegetação
    - edificações
    
    Responda em português.
    """
    
        answer = self.ask_ollama(
            prompt=prompt,
            model=model,
            timeout=120,
            num_predict=200,
        )
    
        print(answer)
    
        return answer