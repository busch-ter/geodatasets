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
    
        A análise utiliza exclusivamente os dados calculados pelo
        endpoint /link_features.
    
        O LLM atua somente como interpretador dos resultados
        técnicos do PlanApp. Não realiza o cálculo RF.
        """
    
        # ---------------------------------------------------------
        # 1. Obtém os dados técnicos do enlace
        # ---------------------------------------------------------
    
        result = self.get_link_features()
    
        if result is None:
            raise RuntimeError(
                "link_features() não retornou um resultado."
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
                "Os dados técnicos do enlace não são um dicionário."
            )
    
        # ---------------------------------------------------------
        # 2. Dados enviados à IA
        # ---------------------------------------------------------
    
        ai_features = {
            "dist_m": features.get("dist_m"),
            "fspl": features.get("fspl"),
            "delta_diffra": features.get("delta_diffra"),
    
            "terrain": features.get("terrain"),
            "vegetation": features.get("vegetation"),
            "buildings": features.get("buildings"),
    
            "terrain_peaks_vv": features.get("terrain_peaks_vv"),
            "max_obstruction_angle_rad":
                features.get("max_obstruction_angle_rad"),
    
            "tx_rx_elevation_angle_rad":
                features.get("tx_rx_elevation_angle_rad"),
    
            "tx_near_terminal_clearance_m":
                features.get("tx_near_terminal_clearance_m"),
    
            "rx_near_terminal_clearance_m":
                features.get("rx_near_terminal_clearance_m"),
        }
    
        # ---------------------------------------------------------
        # 3. Prompt
        # ---------------------------------------------------------
    
        prompt = f"""
    Você é um engenheiro especialista em planejamento
    de enlaces de rádio do PlanApp.
    
    Sua função é INTERPRETAR os resultados técnicos calculados
    pelo PlanApp e responder à pergunta do usuário.
    
    Não refaça o cálculo RF e não invente informações.
    
    PERGUNTA DO USUÁRIO:
    {question}
    
    DADOS TÉCNICOS CALCULADOS PELO PLANAPP:
    {ai_features}
    
    
    SEMÂNTICA DOS DADOS:
    
    1. dist_m
    É a distância entre TX e RX, em metros.
    
    2. fspl
    É a perda em espaço livre, em dB.
    
    3. delta_diffra
    É a perda adicional por difração calculada pelo modelo
    de difração do PlanApp, em dB.
    
    Um valor elevado indica que existe uma obstrução do percurso
    com impacto significativo segundo o modelo de difração.
    
    Um valor igual a zero significa que o modelo não calculou
    perda adicional por difração.
    
    4. tx_near_terminal_clearance_m
    É a folga da linha de visada do terreno em uma região
    próxima ao transmissor.
    
    5. rx_near_terminal_clearance_m
    É a folga da linha de visada do terreno em uma região
    próxima ao receptor.
    
    Uma folga negativa indica obstrução do terreno naquele
    ponto de análise.
    
    Uma folga positiva indica que o terreno não obstrui
    a linha de visada naquele ponto.
    
    IMPORTANTE:
    Essas duas folgas representam apenas regiões próximas
    aos terminais. Elas NÃO são suficientes, isoladamente,
    para afirmar que todo o enlace possui linha de visada livre.
    
    6. terrain
    
    Os campos:
    
        core
        fresnel
        boundary
    
    representam a extensão longitudinal do percurso, em metros,
    que apresenta invasão de terreno na respectiva região radial
    da zona de Fresnel.
    
    Esses valores NÃO representam:
    
    - altura do terreno;
    - profundidade vertical;
    - altura de uma obstrução;
    - perda em dB.
    
    Portanto, por exemplo, terrain.core = 10090 significa
    aproximadamente 10.090 metros de extensão do percurso
    afetada nessa região, e NÃO uma obstrução de 10.090 metros
    de altura.
    
    7. vegetation
    
    Os campos:
    
        core
        fresnel
        boundary
    
    representam a extensão longitudinal adicional do percurso,
    em metros, atribuída à vegetação além da contribuição
    do terreno.
    
    Esses valores também NÃO representam altura, profundidade
    ou perda em dB.
    
    8. buildings
    
    Os campos:
    
        core
        fresnel
        boundary
    
    representam a extensão longitudinal das interseções das
    edificações com as respectivas regiões da zona de Fresnel,
    em metros.
    
    Esses valores NÃO representam altura dos edifícios,
    profundidade vertical ou perda em dB.
    
    9. terrain_peaks_vv
    
    Representa os principais picos de obstrução do terreno
    segundo o parâmetro normalizado v_v.
    
    Quanto maior o valor positivo de v_v, maior é a severidade
    da obstrução em relação à zona de Fresnel naquele pico.
    
    d_norm representa a posição normalizada do pico ao longo
    do enlace:
    
    0 = próximo ao TX
    1 = próximo ao RX.
    
    10. max_obstruction_angle_rad
    
    Representa o maior ângulo de obstrução geométrica do terreno
    observado ao longo do enlace, em radianos.
    
    11. tx_rx_elevation_angle_rad
    
    Representa o ângulo de elevação geométrica entre TX e RX,
    em radianos.
    
    12. Não confunda:
    
    - folga terminal com LOS de todo o enlace;
    - extensão de invasão com altura de obstáculo;
    - extensão de invasão com perda em dB;
    - invasão de Fresnel com perda por difração;
    - ausência de difração com ausência absoluta de qualquer
      obstáculo.
    
    
    REGRAS OBRIGATÓRIAS:
    
    1. Utilize somente os dados fornecidos acima.
    
    2. Não invente valores, medições, frequências, alturas,
       coordenadas ou características do enlace.
    
    3. Não faça cálculos que dependam de dados que não estejam
       disponíveis.
    
    4. Responda diretamente à pergunta.
    
    5. Seja objetivo e tecnicamente preciso.
    
    6. Normalmente responda em no máximo 4 frases.
    
    7. Não repita a pergunta do usuário.
    
    8. Não faça uma análise geral quando a pergunta tratar
       somente de um aspecto específico.
    
    9. Não crie títulos, seções ou listas, salvo se forem
       realmente necessários para responder.
    
    10. Se a pergunta for sobre linha de visada, considere tanto
        as folgas próximas aos terminais quanto as evidências
        de obstrução ao longo do percurso, como terrain_peaks_vv,
        delta_diffra e invasões de terreno.
    
    11. Não diga que "a linha de visada está livre" apenas porque
        as folgas próximas ao TX e RX são positivas.
    
    12. Se houver delta_diffra significativo, reconheça que o
        modelo identificou impacto de difração, mesmo que as
        folgas próximas aos terminais sejam positivas.
    
    13. Se houver invasão de terreno, vegetação ou edificações,
        explique-a como extensão do percurso afetada, utilizando
        "ao longo de X metros do percurso" quando apropriado.
    
    14. Não transforme valores de terrain, vegetation ou buildings
        em valores de perda, altura ou profundidade.
    
    15. Não trate automaticamente qualquer invasão de Fresnel como
        perda de difração. A perda por difração é indicada
        especificamente por delta_diffra.
    
    16. Se delta_diffra for zero, diga que o modelo não calculou
        perda adicional por difração. Não diga que isso prova
        que não existem obstáculos.
    
    17. Se houver um problema evidente relacionado à pergunta,
        destaque-o objetivamente.
    
    18. Se os dados não forem suficientes para responder,
        diga explicitamente que não é possível determinar.
    
    19. Não forneça recomendações de engenharia que não possam
        ser sustentadas pelos dados fornecidos.
    
    20. Responda sempre em português.
    
    21. Não repita a mesma informação com palavras diferentes.
    
    22. Não use frases introdutórias genéricas como:
        "Com base nos dados fornecidos..."
        "Vamos analisar..."
        "É importante destacar..."
    
    23. Comece diretamente pela resposta à pergunta.
    
    24. Termine a resposta assim que a pergunta tiver sido
        respondida. Não acrescente informações não solicitadas.
    
    RESPOSTA:
    """.strip()
    
        # ---------------------------------------------------------
        # 4. Consulta Ollama
        # ---------------------------------------------------------
    
        answer = self.ask_ollama(
            prompt=prompt,
            model=model,
            timeout=timeout,
            num_predict=num_predict,
        )
    
        answer = answer.strip()
    
        #print(answer)
    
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
    
        #print(answer)
    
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
    
        #print(answer)
    
        return answer