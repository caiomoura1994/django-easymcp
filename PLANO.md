# MCP em projetos Django existentes

> Registro histórico do planejamento inicial. Consulte a [documentação da versão implementada](README.md) para usar a biblioteca.

**Primeira entrega** — expor funções Python e views Django REST Framework com `@mcp.tool` e selecionar ações de um ViewSet existente com `mcp.register()`. O desenvolvedor configura o acesso ao MCP uma vez. Cada operação DRF continua decidindo quais dados e ações o usuário pode acessar.

Rascunho de API inspirado no [tutorial de MCP do FastAPI](https://fastapi.tiangolo.com/tutorial/mcp/). `django_easymcp` é um nome provisório. A biblioteca ainda não foi implementada.

## Configuração única do projeto

```python
# config/mcp.py
from django_easymcp import MCP

mcp = MCP("Loja", auth="drf")
```

```python
# config/urls.py — manter as rotas atuais
from django.urls import path
from .mcp import mcp

urlpatterns += [path("mcp", mcp.as_view())]
```

`auth="drf"` é a proposta para projetos que já usam DRF e clientes com credenciais configuráveis. O ponto de entrada utiliza os autenticadores compatíveis do projeto e exige usuário autenticado. O DRF será uma dependência opcional para quem usar apenas funções Python com outro mecanismo de autenticação.

### Login interativo para projetos sem OAuth

**Com `auth="oauth"`, a biblioteca instala o provedor dentro do próprio Django.** O [plano de instalação e consentimento](OAUTH.md) detalha os comandos propostos, o login, os templates personalizáveis e a validação com Django OAuth Toolkit 3.4.2. Nesse modo, o instalador registra o conjunto de rotas `mcp.urlpatterns()` no lugar da rota isolada `mcp.as_view()`. Os três formatos de registro a seguir continuam iguais.

## 1. Expor uma função Python

Se o serviço já existe, importá-lo em `config/mcp.py` e registrá-lo. A view da loja continua usando a função original.

```python
from loja.services import consultar_estoque

mcp.tool(consultar_estoque)
```

Para oferecer uma resposta personalizada, o desenvolvedor pode trocar o registro acima pelo decorador. Assim, a IA recebe apenas a disponibilidade e a quantidade permanece interna.

```python
@mcp.tool
def tem_estoque(sku: str) -> bool:
    """Indica se o produto está disponível para compra."""
    return consultar_estoque(sku) > 0
```

A assinatura tipada define os argumentos e a docstring descreve a ferramenta. A função decorada continua chamável normalmente. Uma função independente usa a política do servidor e as regras do serviço. Permissões de outras views que usam essa função não são herdadas.

## 2. Expor uma operação DRF

Imagine uma rota existente, `GET /pedidos/<int:pk>/`. Depois de importar `mcp`, a única linha nova na view é `@mcp.tool`.

```python
# pedidos/views.py — demais imports do projeto omitidos
from config.mcp import mcp

@mcp.tool
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def consultar_pedido(request, pk):
    """Consulta um pedido do usuário autenticado."""
    pedido = get_object_or_404(Pedido, pk=pk, cliente=request.user)
    return Response(PedidoSerializer(pedido).data)
```

A IA informa apenas `pk`. A aplicação identifica o usuário. Se a API esconde um pedido de outra pessoa com um 404, a ferramenta deve preservar essa decisão sem revelar que o pedido existe.

| Formato existente | Onde marcar | O que fica disponível |
| --- | --- | --- |
| Função com `@api_view` | Acima de `@api_view(["GET"])` | A consulta daquela rota |
| `APIView` | Sobre o método `get` | Só esse método |
| `ViewSet` | Sobre `list` ou `retrieve` | Só a ação marcada |
| Ação personalizada | Acima de `@action` | Só a ação, com a configuração do roteador |

Se a mesma função atender a mais de um verbo ou rota, pedir uma seleção explícita, como `@mcp.tool(method="GET", route="pedidos:detalhe")`. Para parâmetros de consulta manuais, aceitar um serializer de entrada opcional. Os nomes dessas opções são propostas.

## 3. Registrar um ViewSet sem editar a API

Em `config/urls.py`, depois de importar a instância de `mcp` e antes de chamar `mcp.as_view()`, selecionar as ações de uma classe já registrada no roteador DRF. Assim, `config/mcp.py` pode ser importado pelos módulos das views sem criar uma dependência circular.

```python
from pedidos.views import PedidoViewSet

mcp.register(PedidoViewSet, actions=["list", "retrieve", "create"])
```

O exemplo inclui duas consultas e uma criação. A primeira prova local usará apenas as consultas. `create` só será habilitada quando houver suporte a escrita e permissão para criar. `update`, `partial_update`, `destroy` e as demais ações ficam de fora. Exigir uma lista explícita. Um nome inválido, registro duplicado ou rota ambígua deve gerar erro de configuração. O decorador e o registro usam o mesmo mecanismo de autorização.

## Autenticação com DRF

**Regra de acesso** — para executar uma ação, a conexão precisa ter acesso ao servidor MCP, a ação precisa estar registrada e a API precisa autorizar a operação para o mesmo usuário. Uma camada pode restringir a anterior. Nenhuma pode ampliar seus privilégios.

1. **Entrada em `/mcp`.** Verificar cada requisição, inclusive a descoberta de ferramentas. Partir de `DEFAULT_AUTHENTICATION_CLASSES` do DRF, usando apenas mecanismos suportados pelo modo escolhido. Exigir no mínimo `IsAuthenticated`, mesmo se o padrão da API for `AllowAny`. Permitir ao projeto exigir uma permissão adicional para usar o MCP. Rejeitar configurações incompatíveis sem abrir acesso anônimo.
2. **Identidade.** O autenticador determina `request.user` e `request.auth`. Manter a empresa e os escopos vinculados à identidade verificada durante a chamada. Nunca aceitar credenciais ou substituição do usuário como argumentos da IA. Uma função Python que precise do usuário poderá declarar um parâmetro de contexto injetado pela biblioteca e omitido do esquema da ferramenta.
3. **Operação DRF.** Conferir a configuração efetiva da rota, incluindo `authentication_classes` e `permission_classes` específicas da ação. Usar o verbo real da operação, por exemplo GET para `list`, e o contexto de autenticação que a rota reconhece. Atribuir apenas `request.user` à requisição Django é insuficiente. Se a autenticação da rota exigir outra credencial, recusar antes de executar a ação, sem forçar um usuário ou substituir as classes originais. [Autenticação do DRF](https://www.django-rest-framework.org/api-guide/authentication/).
4. **Resultado.** Aplicar filtros e permissões a cada execução, mesmo se a ferramenta já tiver sido listada. Uma permissão revogada precisa valer na próxima chamada. Nunca devolver o conteúdo de `request.auth` no resultado ou em logs.

### Como o cliente se conecta

| Cenário | O que reaproveitamos | O que falta configurar |
| --- | --- | --- |
| Cliente privado com cabeçalhos configuráveis | Autenticador DRF do projeto, por exemplo `TokenAuthentication` ou um validador JWT | Autorizar explicitamente o uso no MCP do mesmo sistema. É uma integração privada com o DRF, sem fluxo OAuth automático. |
| Cliente remoto com botão de conexão OAuth | Contas Django e login do projeto | Selecionar a URL pública e os clientes autorizados. O módulo opcional fornece o provedor, o consentimento, a descoberta, a emissão e a validação de tokens. |
| Navegador do próprio sistema | Sessão Django, se habilitada explicitamente | Preservar cookie e proteção CSRF no POST a `/mcp`, mesmo quando a operação final usa GET. |

No modo OAuth, um token emitido somente para outra API deve ser rejeitado. Não repassar o token do MCP a serviços externos. A configuração padrão do Simple JWT não valida `AUDIENCE` ou `ISSUER`. A biblioteca deve verificar a compatibilidade e orientar a configuração, sem mudar os padrões globais do projeto. [Autorização do MCP](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization#token-handling), [Simple JWT](https://django-rest-framework-simplejwt.readthedocs.io/en/latest/settings.html#audience) e [sessão e CSRF](https://www.django-rest-framework.org/api-guide/authentication/#sessionauthentication).

## Como preservar as permissões

1. **Registrar apenas o que foi selecionado.** O decorador preserva o objeto original. Após carregar as URLs, vincular cada registro ao método, à rota e à ação correspondentes. Nunca executar o método DRF isoladamente como função comum.
2. **Selecionar os argumentos.** Obter parâmetros da URL, filtros declarados e serializers quando disponíveis. Validar os argumentos antes de usar a rota e rejeitar campos desconhecidos. O cliente não escolhe uma URL ou um verbo arbitrário. [Limites da inferência de parâmetros no DRF](https://www.django-rest-framework.org/api-guide/schemas/#autoschema).
3. **Executar a rota original.** Despachar internamente pelo Django preservando middleware, configuração do roteador, autenticação, permissões, limites de requisições, filtros e serialização. [Ciclo das views](https://www.django-rest-framework.org/api-guide/views/) e [ações de ViewSets](https://www.django-rest-framework.org/api-guide/viewsets/).
4. **Preservar o resultado.** Devolver apenas a resposta permitida pela API. Mapear falhas de acesso e limites para o formato MCP, sem detalhes internos, novos privilégios ou consultas alternativas ao banco. Manter a distinção entre erros de autenticação do MCP e erros da operação DRF.

**Limite importante** — uma listagem precisa filtrar os registros visíveis ao usuário na própria API. O DRF não aplica automaticamente a permissão por objeto a cada item de uma lista. Reutilizar a rota preserva as proteções existentes e também suas limitações. [Permissões por objeto no DRF](https://www.django-rest-framework.org/api-guide/permissions/#limitations-of-object-level-permissions).

## Validação já realizada

Experimento isolado com Django 5.2.20 e DRF 3.18.3. Comparei o cliente de teste do Django com uma chamada interna via WSGI à mesma rota. Usei um decorador de marcação, middleware de teste, dois usuários fictícios e um chamador anônimo. Os 9 pares de respostas coincidiram em código HTTP e conteúdo JSON.

| Rota | Alice | Bob | Anônimo |
| --- | --- | --- | --- |
| Função `@api_view` | 200, dados de Alice | 200, dados de Bob | 401 |
| `APIView.get` com permissão por objeto | 200 | 403 | 401 |
| `ViewSet` com `@action` restrita à administração | 200 | 403 | 401 |

A ação `list` sem marcação ficou fora da seleção de teste. O experimento cobriu o despacho DRF com credenciais fictícias.

Em um segundo experimento, 15 verificações passaram com SQLite em memória, usuários de teste, `TokenAuthentication` do DRF e sessão com CSRF. A entrada exigiu um usuário autenticado e uma permissão de teste para MCP. O teste cobriu o bloqueio de um usuário que ainda tinha acesso à API, a revogação de token e de permissão, uma ação exclusiva de administradores e outra restrita a sessão.

O segundo experimento chamou a entrada e as rotas separadamente. No terceiro, conectei um POST de teste a ações GET do roteador no mesmo processo Django. As 11 verificações passaram. Com `TokenAuthentication` nas duas pontas do mesmo aplicativo privado, Alice e Bob mantiveram suas identidades e apenas Alice pôde acessar o relatório administrativo. O teste recusou uma ação que exigia sessão, uma ação fora da lista e uma tentativa de fornecer outra identidade. O registro das rotas era manual.

Também [validei o fluxo OAuth local](OAUTH.md#o-que-foi-testado) em uma rota DRF de teste. Faltam um cliente MCP real de ponta a ponta, a integração de identidade com as views existentes, JWT, a seleção automática das rotas e o isolamento entre empresas.

## Próxima prova de conceito

1. Montar `/mcp` com `auth="drf"` e registrar uma função tipada, uma view decorada e um ViewSet com `list` e `retrieve`. Avaliar o [django-stateless-mcp](https://django-stateless-mcp.readthedocs.io/en/stable/usage/) como base para o transporte.
2. Testar a descoberta e a execução com um cliente MCP real. Confirmar que a ferramenta só aceita os parâmetros esperados e que operações sem marcação são inacessíveis até por nome.
3. Comparar os dados e as decisões de acesso da API e do MCP com a mesma identidade. Cobrir usuários de empresas diferentes, credenciais inválidas, permissão revogada, filtros e limites de requisição.
4. Estender a validação para gravações com serializers, permissões próprias de cada verbo e testes de efeitos duplicados. A primeira prova usa GET para isolar o risco de acesso.

**Estimativa** — 1 a 2 dias de desenvolvimento para uma prova local de leitura com `TokenAuthentication` e os três formatos de registro. OAuth, gravações e adaptações para projetos específicos ficam fora dessa estimativa.
