import unittest

from app.api.router import api_router


class APIRouterTests(unittest.TestCase):
    def test_simple_proposals_routes_are_registered(self):
        paths = {route.path for route in api_router.routes}

        self.assertTrue(
            any(path.startswith("/simple-proposals") for path in paths),
            "Proposal automator API should be registered when the module is available.",
        )


if __name__ == "__main__":
    unittest.main()
